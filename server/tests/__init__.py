"""시험. DB가 필요한 것은 `BATON_TEST_DATABASE_URL`의 PostgreSQL에서 돈다."""

import os

DATABASE = os.environ.get("BATON_TEST_DATABASE_URL", "postgresql://baton:baton@127.0.0.1:55432/baton_test")
