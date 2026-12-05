---
terms: DynamoDB, dynamodb, `DynamoDBClient`, single-table, GSI, LSI, `TransactWriteItems`, `transact_write_items`, `KeyConditionExpression`, `ConditionExpression`, `ConditionalCheckFailedException`, `LastEvaluatedKey`, `ExclusiveStartKey`, `TypeSerializer`, `TypeDeserializer`, `mypy_boto3_dynamodb`, PynamoDB, pynamodb
---

# DynamoDB (boto3)

Read only when the project stores data in DynamoDB. The neutral data access rules in the main skill (section 4) still apply; this file says how to follow them with DynamoDB through `boto3`. If the repo uses an object mapper (PynamoDB), follow it: its models are the persistence models, and every rule below still holds.

DynamoDB is a choice, not a default: the main skill proposes a relational database. When the project needs ad hoc queries, reporting or joins across many entities, say so before committing to DynamoDB.

## Client

- One client per process, following the main skill's process lifecycle (at startup in a server, at module level in a serverless function), passed into the repositories. Repositories never create clients.
- Table name, region and an optional `endpoint_url` (for DynamoDB Local) come from `Settings`; never hardcoded:

  ```python
  class Settings(BaseSettings):
      dynamodb_table: str
      aws_region: str
      dynamodb_endpoint_url: str | None = None
  ```

- Which interface: what the repo uses. For new code, the Table resource (`boto3.resource("dynamodb").Table(name)`) for item operations and its `resource.meta.client` for `transact_write_items`: both take and return plain Python values. Resources are frozen by AWS (no new features) and are **not thread-safe**: when calls run in a thread pool, or the code needs a newer API, use the low-level client with `TypeSerializer` / `TypeDeserializer` instead.
- Set timeouts and retries once, in a `botocore.config.Config(connect_timeout=..., read_timeout=..., retries={"mode": "standard"})`.
- `boto3` is blocking. In an async app, either run repository calls with `await asyncio.to_thread(...)` (then use the thread-safe client), or use `aioboto3` with its client opened at startup. Never call `boto3` directly inside a coroutine.
- Numbers come back as `Decimal`, and `float` is rejected on write. Convert inside the repository; no `Decimal` surprises leak to the rest of the code.

## Model the access patterns first

Before designing keys, list every read and write the feature needs (by which key, filtered how, sorted how, how many items). The list goes in the spec or RFC. DynamoDB answers only the queries its keys were designed for.

**One table per aggregate or single-table design.** Propose one with one line of reasoning and let the user confirm. Record it in the Stack (e.g. `Data access: DynamoDB, single-table`).

| Choose | When |
|---|---|
| **One table per aggregate** | Few entity types that are read independently, access patterns still changing, a small or early project. The default when unsure. |
| **single-table** | Several entity types read together in one `Query` (a customer and their orders, an order and its lines), stable and known access patterns, transactions across entity types. |

Never mix both styles for the same aggregate. Moving to single-table later is a data migration, planned as an RFC.

**single-table conventions:**
- Generic key names: `PK`, `SK`, and `GSI1PK` / `GSI1SK` for overloaded indexes. Values are prefixed by entity: `CUSTOMER#<id>`, `ORDER#<id>`, `LINE#<n>`.
- Every item has an `entity_type` attribute, so readers and backfills can tell items apart.
- Keys are built by functions in one module of the persistence layer (`keys.py`: `order_pk(order_id)`, `order_sk()`). Never format key strings anywhere else.

**For both styles:**
- Reads use `Query` with a `KeyConditionExpression` (built with `boto3.dynamodb.conditions.Key`/`Attr`, not hand-written strings). `Scan` only in maintenance scripts and backfills, never in a request, job or invocation path.
- A GSI for each extra access pattern. GSI reads are eventually consistent; read the base table with `ConsistentRead=True` when the code must see its own write. An LSI can only be created with the table, so avoid it unless the pattern is certain.
- Partition keys with high cardinality (ids, not statuses or dates), so traffic spreads.
- Items stay small (hard limit 400 KB): large payloads go to object storage, with the key stored in the item.
- Pagination: follow `LastEvaluatedKey` / `ExclusiveStartKey`. An API exposes it as an opaque cursor (JSON-safe, then base64url), never as an offset.

## Repositories and units of work

- Repositories own every table call: key building, expressions, item ↔ model mapping. Raw item dicts never leave them. They return persistence models (simple level) or domain entities (hexagonal), as the main skill says.
- There is no session: a write is durable when the call returns. So "repositories never commit" means:
  - A change to **one item** is its own unit of work: the repository writes it.
  - A change to **several items that must succeed together** goes through a unit of work: repositories add operations to it, and the code that opened it runs one `transact_write_items` at the end (up to 100 items, pass a `ClientRequestToken` so a retry isn't applied twice). With hexagonal, that's a `UnitOfWork` port in `application`, implemented in the persistence adapter.
- Conditions protect invariants, not code checks before a write:
  - Create: `ConditionExpression=Attr("PK").not_exists()`; a duplicate becomes a business exception (`OrderAlreadyExists`).
  - Update: a `version` attribute and `Attr("version").eq(expected)` for optimistic locking; a conflict becomes a business exception (`ConcurrentUpdate`).
  - Idempotent consumers (main skill's rule): a conditional put of a processed-message item (with a TTL) before the side effect.
- `botocore` errors never leave the repository: catch `ClientError`, check `error.response["Error"]["Code"]` (`ConditionalCheckFailedException`, `TransactionCanceledException`…) and raise the business layer's own exceptions. Throttling and transient errors are retried by the client config, not by hand.

## Tables, indexes and migrations

- Tables, key schema, GSIs, TTL, billing mode and point-in-time recovery are infrastructure: they live in the repo's IaC, never created by application code at startup (only tests create tables). On-demand billing for new tables unless the repo says otherwise; point-in-time recovery on.
- The main skill's migration rule becomes:
  - **Table and index changes** ship in the IaC, reviewed like any migration. Adding a GSI backfills by itself; changing a table's key schema means a new table plus a data copy (an RFC).
  - **Item shape changes** have no `ALTER`. Additive attributes get a default when read. A breaking change adds a `schema_version` attribute and either migrates on read or runs a backfill script.
  - A backfill is a script in `scripts/`, paginated, idempotent and safe to re-run. Never edit one that already ran somewhere; write a new one.

## Tests with moto

- Business logic: fakes, as in the main skill. No `boto3`.
- Repository tests run against `moto` (`mock_aws`), never real AWS. The fixture sets fake credentials and a region first, creates the client inside the mock, creates the table, and passes the client to the repository:

  ```python
  @pytest.fixture
  def table(monkeypatch: pytest.MonkeyPatch) -> Iterator[Table]:
      monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
      monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
      monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
      with mock_aws():
          resource = boto3.resource("dynamodb")
          yield create_table(resource)  # tests/dynamodb_tables.py
  ```

- `create_table` mirrors the IaC definition (key schema, every GSI). Change both in the same change; a test table that drifts from the real one tests the wrong thing.
- Test what the conditions protect: a duplicate create raises the business exception, a stale `version` raises the conflict, a transaction rolls back as a whole, a listing walks several pages (write more items than the page `Limit`).
- What moto doesn't reproduce: throttling and capacity, GSI lag (moto is immediately consistent), some expression edge cases. When those matter, run the same repository tests against DynamoDB Local in a container through `dynamodb_endpoint_url`; if it isn't available, say what is untested instead of assuming moto covers it.

## import-linter

In the main skill's import-linter contracts (section 3, both levels), `<db>` is `"boto3", "botocore"` (add `"aioboto3"` or `"pynamodb"` when the project uses them). Type-only imports of `mypy_boto3_dynamodb` go under `if TYPE_CHECKING:` and stay in the persistence layer.

## Setup

```bash
uv add boto3
uv add --dev "moto[dynamodb]" "boto3-stubs[dynamodb]"
```
