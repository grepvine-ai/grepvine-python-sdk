# Contributing to the Grepvine Python SDK

`README.md` is the user guide and the landing page of the documentation site.
This file covers how the SDK is built, tested, documented and released.

## Reporting issues and proposing changes

Report bugs and ask for features in GitHub issues. Pull requests are welcome
for the hand-written code, tests, examples and documentation; for anything
larger, open an issue first. The API itself, and so `spec/openapi.json`, is
owned by the Grepvine team: to request an API change, open an issue rather
than editing the snapshot. Report security vulnerabilities privately as
described in [`SECURITY.md`](SECURITY.md), never in a public issue.

Contributions are accepted under the Apache License 2.0, the license of this
repository.

## How the SDK is built

Most of the package is generated from the API contract by
`openapi-python-client==0.29.1`; a small hand-written part adds what a
generator cannot know.

### Generated

- `spec/openapi.json` is the full public contract, exported from
  the Grepvine service without filtering operations or components.
  `spec/source.json` records the source repository, commit, the exported
  operation list, and the snapshot checksum. The Grepvine team changes the
  contract; never edit the snapshot here.
- `sdk-operations.json` names the method of every operation: its value is the
  resource path and method name, in camelCase (`"putObjects": ["documents",
  "putBatch"]`). The TypeScript SDK (`grepvine-ai/grepvine-typescript-sdk`)
  holds an identical copy, so both SDKs name every method the same way;
  Python uses the snake_case form of each segment (`documents.put_batch`,
  `api_keys`). Generation fails when an operation of the contract has no
  entry, or an entry names an operation the contract lacks.
- `scripts/generate.py` runs the generator on the snapshot and writes the
  private package `src/grepvine/_generated`: the HTTPX transport, the attrs
  models, one module per operation with `sync_detailed` and
  `asyncio_detailed`, and `api/resources.py`. That module holds the resource
  classes (`Organizations` with `members`, `Indexes`, `Documents`, `Search`,
  `APIKeys`, `Account`, `DeviceLogin`, each with an `Async` twin) and the
  root classes `_GeneratedClient` and `_GeneratedAsyncClient`. The custom
  template `scripts/templates/api_init.py.jinja` renders them from the
  generator's `endpoint_collections_by_tag` and the naming map, which
  `generate.py` writes into the template directory as `sdk_resources.jinja`.
  Each method reuses the generator's own `arguments` and `docstring` macros,
  delegates to the operation's `sync_detailed` or `asyncio_detailed`, and
  returns the decoded model of a successful answer.
- Every method, on the resources and on the scoped classes, follows one
  convention, rendered by the template's `method` macro: path parameters by
  position, and the request body's fields, query parameters and headers by
  name. An optional argument defaults to `None`, which leaves it out of the
  request. An enum takes its string value (typed as a `Literal`), a key/value
  model such as `IndexTags` takes a mapping, and a list of models takes
  models or mappings. A listing (an operation with a `page` parameter) gets a
  `_page` method that returns one page, and, when its page holds only
  `results` and `pagination`, an iterator method over every result. A search
  page may also carry `count`, which only the `count` output fills: its
  iterator takes every output but `count`, and `count` is hand-written.
  Docstrings
  carry the contract's descriptions, enum values and defaults.
  `generate.py` fails when a body field has the name of a parameter of the
  same operation, since both would be keyword arguments.
- `sdk-scopes.json` (Python only, for now) defines the scoped classes:
  `IndexClient` holds an index's organization and name, so its methods take
  neither. Each entry maps an operation to a method name; a name starting
  with `_` is generated private, and an entry `[name, {"field": "bound"}]`
  fills a body field from a bound parameter (`createIndex` takes the index
  name from the client). `tests/test_coverage.py` checks that every
  operation on an index's path is on `IndexClient`.
- `sdk-waiters.json` names the operations whose work the service finishes in
  the background: creating an index and deleting one. Each such method
  returns a pending object (`IndexCreation`, `IndexDeletion` and their `Async`
  twins), whose `result` is the answer and whose `wait(timeout)` reads the
  `poll` operation, with the `arguments` taken from the original call, until
  the state is one of `done` (or the resource is gone, for `"gone"`). A state
  in `failed` raises `OperationFailedError`, and running out of time raises
  `WaitTimeoutError`; both are `WaitError`s. `indexes.wait_until_ready` and
  `device_login.authorize` raise the same errors. Deleting an organization is not listed:
  the organization reads as not found as soon as the call returns.
- Models read a field the service left out as `None`, or `[]` for a list,
  never as the generator's internal "not set" value, and leave an optional
  field set to `None`, or an empty list, out of a request.
  `absent_fields_as_none` in `generate.py` adapts the generator's model
  template for this, and fails generation when a new generator version no
  longer matches it. A required field is always sent, so a required nullable
  one, such as the `expires_at` of a new key, sends `None` as `null`. An
  optional `None` cannot be sent, so `device_login.authorize` builds its own
  request to send `expires_at` as `null` (a key that never expires).
- The adapter in `generate.py` makes these changes before generating: the
  `If-None-Match` constant becomes a singleton enum; the NDJSON batch body
  becomes a binary `File` whose bytes the template buffers so both HTTPX
  clients can send it (the original media type is kept); `Idempotency-Key`
  becomes optional and the `X-Csrf-Token` header is dropped from the
  operations, because the client sends both itself; and the docstrings name
  the SDK's errors. Generation fails on generator warnings or a missing
  operation. Never edit `_generated` by hand: change the contract, the map,
  the generator configuration (`openapi-python-client.yaml`), the template or
  the adapter, and regenerate. Generating twice gives no diff.

### Hand-written

| Path | Contents |
| --- | --- |
| `src/grepvine/_client.py` | `Client` and `AsyncClient`, built on the root classes: options, the `httpx.Client` subclasses whose `send` retries and raises the SDK's errors (`_HTTP`, `_AsyncHTTP`), bearer authentication, the agent token (`_AgentToken`, an `httpx.Auth` that signs requests to the service, exchanges the secret and refreshes a refused token), the session after `account.login`, closing, `client.index`, and the default client behind `grepvine.index`. |
| `src/grepvine/_config.py` | Settings resolved like `gv`: argument, environment variable, configuration file, default. |
| `src/grepvine/_index.py` | `IndexClient` and `AsyncIndexClient` on the scoped classes: `put` (text, bytes, a path, a file, or chunks and async chunks streamed with a form it writes itself), `put_many`, `list` with prefixes, `count`, `wait_until_ready`. |
| `src/grepvine/errors.py` | The exceptions, and `map_error`, the one function every error answer goes through. |
| `src/grepvine/_retry.py` | `RetryPolicy` and the retry decisions of `send` (`_Attempts`), which also add the `Idempotency-Key` of every write, and the rules for content that can be sent only once. |
| `src/grepvine/_helpers.py` | `paginate`, `Prefix`, and subclasses of four resource classes adding `indexes.wait_until_ready`, `documents.put_many`, `documents.list` (which also yields prefixes), `search.count` (which follows the pages of a count and adds up its groups) and `device_login.authorize`. |
| `src/grepvine/models.py` | Exports the models under their API names. |

Retries live in `send` of the client's `httpx.Client` subclass, above
authentication: every attempt goes through httpx's `send`, so the auth step
runs again and an agent token is set as the attempt is sent. A retried
request is the same request, idempotency key included. `send` follows
redirects one hop at a time and retries a failed hop on its own, so a write
answered with a redirect is never sent again. Like httpx, it keeps the
client's auth only while the chain stays on the service's origin; once a hop
leaves it, every later hop goes with no auth at all (`_redirected_auth`), so
neither the token nor a user name and password in a `Location` is sent. A hop
from http to https of the same host has left the origin too: httpx keeps its
`Authorization`, so `_redirect` drops the token it would carry unsigned. It retries only errors a
transport raised: `_network` wraps each transport to mark them, so the same
error raised by an event hook stops the request. Content is sent again only
when httpx can read it again (`_retry.replayable`): bytes, a form or JSON, a
list or tuple of chunks, multipart files that can seek back to their start, or a file
given as content that can seek, which `_retry.rewind` returns to where it
started before each send, as requests and botocore do;
anything else, such as `put`'s stream (marked with the `_retry.ONE_WAY`
extension for its message), an iterator or a stream of the caller's own, is
sent once: `send` returns its answer or raises its failure. The agent token's
exchange goes through the same client with `auth=None` and
`follow_redirects=False`, so it has the client's timeout and retries and the
secret goes only to the token endpoint. A renewal while the current token can still be kept
carries the `_retry.SINGLE` extension, one attempt with no wait after a 429,
and timeouts cut to the time it can still be kept, so that its failure leaves
the token in use, for `EARLY_GRACE` seconds past that limit too; if it fails
later, or after a refusal dropped the token, `_token` exchanges at once with
retries (`_after_failure` returns None). `send` raises the SDK's error for the
final answer, before the operation decodes it, so methods return only
successful answers; a response hook would run inside each attempt, before the
auth step could refresh a refused token. The helpers keep the names the TypeScript SDK uses
(`paginate`, `waitUntilReady`, `authorize`, `putMany`, `count`).

A client reads `GREPVINE_API_KEY`, `GREPVINE_AGENT_SECRET`, `GREPVINE_API_ENDPOINT`,
`GREPVINE_ORGANIZATION` and `gv`'s configuration file unless created with
`trust_env=False`; `Client.from_env()` and `Client.from_config(path)` read one
of those sources alone (`_config.environment` and `_config.read_file`). The
tests' autouse `no_configuration` fixture clears those variables and points
`HOME` at a temporary directory, so a developer's own configuration never
reaches a test.

The client hands httpx its own transports, so httpx does not apply the proxy
variables by itself: `_network` in `_client.py` builds a transport per proxy
pattern from httpx's own reading of `HTTP_PROXY`,
`HTTPS_PROXY`, `ALL_PROXY` and `NO_PROXY` (`httpx._utils.get_environment_proxies`,
pinned with httpx below 0.29). The transports keep httpx's default reading of
`SSL_CERT_FILE` and `SSL_CERT_DIR`. `trust_env` concerns only the Grepvine
settings, never the network; a proxy chosen in code is an
`httpx.HTTPTransport(proxy=...)` passed as `transport`. The tests clear the
proxy variables too; `tests/test_proxy.py` runs a local server as the proxy.

`tests/test_samples.py` runs every Python block of the README and every
program in `examples/` against `tests/fake_service.py`, an in-memory service
that keeps state and enforces the rules a sample can get wrong (names that
must exist, ownership going to a member, index states, conditional writes).
Change a README block or an example, and this test runs it.

`tests/test_coverage.py` checks that `sdk-operations.json` names exactly the
operations of the contract and of `spec/source.json`, and that each one is a
method on both clients that calls that operation. When the API gains an
operation, generation and CI fail until the map has an entry.

## Development

Python users need neither Node.js nor the generator; contributors run
everything through `uv` from the repository root:

```sh
uv sync --frozen
uv run --frozen python scripts/generate.py   # then check `git status` shows no change
uv lock --check
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy
uv run --frozen pytest
uv build
uv run --frozen python scripts/check_package.py
uv run --frozen python scripts/build_docs.py
```

The tests answer requests with `httpx.MockTransport` from a scripted service
(`tests/conftest.py`), so they need no network, and a fake clock replaces
sleeping. Most tests run once with `Client` and once with `AsyncClient`
through the `fx` fixture. Warnings are errors.

Optional live tests in `tests/test_live.py` create and delete a uniquely
named index. Set `GREPVINE_SDK_TEST_ENDPOINT`, `GREPVINE_SDK_TEST_API_KEY`
and `GREPVINE_SDK_TEST_ORGANIZATION`, then run `uv run --frozen pytest`.

`scripts/check_package.py` installs the built wheel into a fresh environment
and runs synchronous and asynchronous requests against a mock transport, so a
packaging mistake fails CI. The distribution name is provisional until
registry availability is checked before release.

### Examples

`examples/` holds complete programs; the README's Examples section shows how
to run them. They use the public service at `https://api.grepvine.ai` unless
`GREPVINE_API_ENDPOINT` names another, and read `GREPVINE_API_KEY` and
`GREPVINE_ORGANIZATION`.

## Documentation

The documentation site is built with pdoc into the git-ignored `site/`
directory. Its landing page is `README.md`, followed by the reference grouped
by resource; `scripts/build_docs.py` lists the groups and fails when an
exported name is missing from them, when the README's sections are not the
guide's, when a page mentions the private `_generated` package, or when a page
uses a word the docs avoid. The build documents the resource classes and
models under `grepvine` and `grepvine.models`, folds the methods of each
resource's private base class into it, and adds to the `grepvine.models` page
a list of the models each resource uses, found from the method signatures.
Any pdoc warning also fails the build. Open `site/index.html` to read the
result.

User-facing text (the README, docstrings and error messages) describes what
the SDK does, never how it is built: it does not say "generated", "raw",
"convenience", "wrapper" or "layer", and it never mentions service internals
such as storage, caches or background maintenance. Errors say what the caller
can do.

The theme lives in `docs/theme`. See `docs/theme/README.md` before changing
it.

## Repository automation

The workflows below are run by the Grepvine team.

The `Regenerate and validate SDK` workflow can be triggered manually. It
regenerates from the snapshot, runs tests and builds an installed-package
smoke test, then commits generated changes after the checks pass. Pushes and
pull requests validate reproducibility without committing. Grepvine's manual
`Update SDK snapshots` workflow updates both repositories and requests
regeneration.

The `Build and publish SDK` workflow runs the same checks, builds the wheel
and source distribution, and publishes them with PyPI trusted publishing.
Publishing a GitHub release uploads the tag's version (`v0.2.0` becomes
`0.2.0`) to PyPI. A manual run takes a version and a target index: use
`testpypi` to try any version on TestPyPI, or `pypi` for a pre-release
(`0.2.0rc1`, `0.2.0.dev1`), which `pip` installs only when asked for
explicitly or with `--pre`. Final versions go to PyPI only through a release.
Each index needs a trusted publisher for this repository, workflow
`publish.yml`, and a matching `pypi` or `testpypi` environment. TestPyPI
publishing is disabled for now (pypi/support#13008); a manual run with
`testpypi` fails until it is restored.

## Releasing

The version is not written anywhere in the repository: `hatch-vcs` takes it
from git tags, so a checkout of `v0.2.0` builds `0.2.0` and later commits
build a development version such as `0.2.1.dev3+g1a2b3c4`. The publish
workflow pins it to the release tag or the manual input. Follow [Semantic Versioning](https://semver.org);
while the major version is 0, a breaking change raises the minor version.

1. Check that `main` is green and pick the version. `git log v<last>..main`
   lists what changed since the last release.
2. Publish a release candidate from `main`: run `Build and publish SDK`
   manually with version `X.Y.Zrc1` and index `pypi`.
3. Install it (`pip install grepvine==X.Y.Zrc1`) and run the README and
   `examples/` against a real Grepvine stack. Fix what fails on `main` and
   publish the next candidate.
4. Check that the Python pages of the Grepvine docs match the release.
5. Create a GitHub release with tag `vX.Y.Z` on `main` and notes listing what
   changed, breaking changes first. Save it as a draft for review, then
   publish it. Publishing uploads `X.Y.Z` to PyPI and deploys the API
   documentation.
6. Check `pip install grepvine==X.Y.Z` and the documentation site.

A published version cannot be replaced on PyPI. If a release is broken,
publish a fix as the next patch version.

The `Documentation` workflow builds the API documentation on every pull request
and push to `main`, so a broken docstring reference fails CI. Publishing a
GitHub release (not a pre-release), or running the workflow manually, also
deploys the site to GitHub Pages at the repository's default project URL. The
site documents the latest release only. Before the first deployment, set
**Settings → Pages → Source** to **GitHub Actions**; the workflow creates the
`github-pages` environment on its first run.
