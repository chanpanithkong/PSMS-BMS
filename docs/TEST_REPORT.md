# Test report

Executed from backend using python -m unittest discover -s tests -v. Three grouped tests passed. They exercise numerical results from E1–E18, including the leap-year split, calendar-month clamp and cash rounding. These are unit fixtures and do not certify the transaction endpoints.

Integration, load, branch isolation, financial concurrency, browser acceptance and restore tests remain pending. Docker Desktop's named pipe returned access denied.

## Correction and maturity iteration

Four unit-test methods passed with unittest discovery, including maturity boundary cases and the E1–E18 arithmetic groups. One new PostgreSQL HTTP workflow test was skipped locally. It checks separate approval, rejection of duplicate execution, restored payoff and full refund completion. CI is configured to run this test after Alembic upgrades a disposable PostgreSQL 16 service. CI execution has not been observed.

The private storage unit test passed for distinct generated keys and preserved original bytes. Final local suite: five test methods passed and one PostgreSQL API integration test skipped. Frontend build, TypeScript, lint, backend syntax checks and Compose configuration validation passed.

## Counter documents

Seven local test methods passed. One PostgreSQL workflow test skipped. The two added template tests exercise document identifiers, labels and escaping customer-supplied text. Actual WeasyPrint generation, barcode scanability, Khmer typography, archive migrations, and physical printing remain unverified here. The PostgreSQL test now checks PDF checksums and extracted identifiers, then exercises password changes and deactivation.
