---
terms: Lambda, Mangum, mangum, Powertools, `aws_lambda_powertools`, RDS Proxy, API Gateway
---

# AWS Lambda

Read only when the project runs on AWS Lambda. The main skill's neutral rules still apply (process lifecycle, thin entry points, data access); this file says how to follow them on Lambda. Infrastructure as code (SAM, CDK, Terraform, Serverless Framework) follows what the repo uses; this skill doesn't choose one, and adding one is asked.

## Where the handler goes

- The handler is an entry point, like a router: `def handler(event, context)` parses the event into a typed model, calls one service/use case, and maps the result to the response the trigger expects. No business rules in it.
- Simple level: `src/<pkg>/handlers/<name>.py`, at the same layer as `api/` (in the layers contract: `"<pkg>.api | <pkg>.handlers"`, or only `handlers` when there is no `api`). Hexagonal: `src/<pkg>/adapters/lambda_/<name>.py`, an inbound adapter (the trailing `_` because `lambda` is a keyword).
- One module per function. Wiring (settings, clients, repositories, the service/use case) is built **at module level**, once per execution environment, from the composition root (`dependencies.py` or `container.py`). The handler only uses it.
- Keep imports at module level light: everything imported runs on every cold start.

## Sync by default

The handler is sync. Use sync clients and drivers (`boto3`, sync database drivers, the sync API of the data access library). Async only when an invocation does several I/O calls in parallel that are worth it; then one `asyncio.run(...)` per invocation, and the async clients still created at module level must not be bound to a closed loop (create them inside the run, or keep the loop in a module-level runner).

## HTTP through API Gateway

- A few routes: a plain handler with AWS Lambda Powertools' event handler (`APIGatewayHttpResolver` / `APIGatewayRestResolver`), with the same rules as any HTTP layer (request/response schemas, business errors mapped to status codes at the edge).
- A larger API, or one that must also run as a normal server: the project's ASGI app wrapped with Mangum (`handler = Mangum(create_app())` at module level). The web framework's own reference applies too, with sync or async per the section above.

## Events from queues and streams (SQS, Kinesis, database change streams)

- Messages can arrive more than once: handling must be idempotent. When the side effect isn't naturally idempotent (charging, sending an email), use Powertools' idempotency utility (it needs a persistence store) or a processed-ids table.
- Report failures per message, never fail the whole batch for one bad record: return `{"batchItemFailures": [{"itemIdentifier": ...}]}` (Powertools' `BatchProcessor` does it), with `ReportBatchItemFailures` enabled on the event source mapping.
- SQS: the queue's visibility timeout is at least 6 times the function timeout, and there's a dead-letter queue.
- A long loop checks `context.get_remaining_time_in_millis()` and stops cleanly before the timeout.

## Database connections

- Relational databases: many concurrent environments each open their own connections. Keep one connection per environment (the data access library's reference says how) and put RDS Proxy in front when concurrency can exceed the database's connection limit.
- Databases reached through an HTTP API (no connection to hold): a module-level client, nothing else needed.

## Config and secrets

- Non-secret config comes from the function's environment variables into the usual `Settings` class.
- Secrets come from Secrets Manager or SSM Parameter Store, fetched once per environment and cached (Powertools' `parameters` utility, or the AWS Parameters and Secrets extension), and passed into `Settings` from the composition root. Never secrets in plain environment variables or in the code.

## Logging and tracing

- Powertools `Logger` for structured JSON logs with the request id (`@logger.inject_lambda_context`), instead of plain `logging` setup.
- Tracing follows the Stack's observability choice: Powertools `Tracer` (X-Ray), or OpenTelemetry through the ADOT layer. Not both.

## Python version and architecture

- The managed runtimes are `python3.X`: check AWS's list of supported runtimes for the newest one and cap the project's Python version there (the main skill's version rule can be ahead of Lambda).
- Default architecture `arm64` (Graviton, cheaper), unless a dependency has no arm64 wheel. The packaged wheels must match it.

## Packaging

The project keeps `pyproject.toml` + `uv.lock` as usual; the deployment package is built from the lock:

```bash
uv export --frozen --no-dev --no-emit-project -o build/requirements.txt
uv pip install -r build/requirements.txt --target build/package \
  --python-platform aarch64-manylinux2014 --python-version 3.X --only-binary=:all:
cp -r src/<pkg> build/package/
```

Use `x86_64-manylinux2014` for `x86_64` functions. A zip is limited to 250 MB unzipped; past that, a container image (up to 10 GB) built from the AWS Lambda Python base image. If the repo's IaC tool already builds the package (SAM `BuildMethod`, CDK `PythonFunction`), follow it instead.

## Tests

- Services/use cases: as in the main skill, with fakes, no AWS.
- Handlers: call `handler(event, context)` with real-shaped events stored as JSON in `tests/events/` (from AWS's docs or `sam local generate-event`) and a minimal fake context. Check the parsed input reached the service and the response shape (status code and body, or `batchItemFailures`).
- Adapters that talk to AWS (S3, SQS, AWS databases): `moto` (`@mock_aws`), never real AWS from tests. Wiring built at module level is overridden by building the handler's dependencies through a function the test can call with fakes.

## import-linter

Business logic doesn't know about AWS: add `"boto3", "botocore", "aws_lambda_powertools", "mangum"` to the forbidden modules of `services` (simple) or `domain` and `application` (hexagonal). `boto3` lives in repositories or outbound adapters; Powertools and Mangum only in the handlers.

## Setup

```bash
uv add "aws-lambda-powertools[parser]"
uv add boto3                                # only if the code imports it: the runtime's copy is not pinned
uv add --dev "moto[all]" boto3-stubs
```
