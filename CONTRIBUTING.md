# Contributing

Contributions that improve correctness, safety, and operational clarity are welcome.

## Development expectations

- Preserve read-only monitoring behavior; probes must not submit transactions or mutate remote state.
- Treat RPC endpoints and responses as untrusted input.
- Validate JSON-RPC version, response ID, error/result shape, quantities, and timestamps before using returned values.
- Redact credentials and sensitive URL components from logs and examples.
- Add regression tests for every bug fix, especially malformed responses, invalid URLs, timeouts, and chain mismatches.
- Keep checks deterministic and independent of public RPC availability.

## Local checks

Run the repository's documented test command and compile checks before submitting. If the project has no test command documented yet, include the exact command and environment used in the pull request.

## Pull requests

Explain the failure mode, expected behavior, tests run, and any remaining limitations. Avoid claims of guaranteed uptime or complete provider health based on a single probe.

Never commit API tokens, private keys, wallet seed phrases, or production endpoint credentials. For security-sensitive reports, use [SECURITY.md](SECURITY.md) rather than a public issue.
