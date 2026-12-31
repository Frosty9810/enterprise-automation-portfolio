"""Execute the SQLite inspection examples in the maintained review-aid modules.

For the frozen label checker, count supported labels with a native evidence
pointer and unsupported labels with a documented missing fact. Its own command
also dereferences the accepted values and verifies the publisher byte hashes.

>>> query("frozen/answer-key.json",
...       "SELECT value ->> '$.answerable', count(*), sum(CASE WHEN value ->> '$.answerable' "
...       "THEN json_type(value, '$.accepted_evidence[0].native_pointer') = 'text' "
...       "ELSE length(value ->> '$.missing_fact') > 0 END) "
...       "FROM json_each(?) GROUP BY 1 ORDER BY 1")
[(0, 12, 12), (1, 12, 12)]
"""

import ast
import doctest
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent


class ReleaseSqlExamples(unittest.TestCase):
    def test_module_examples(self):
        with closing(sqlite3.connect(":memory:")) as database:

            def query(relative, statement):
                document = (HERE / relative).read_text(encoding="utf-8")
                return database.execute(statement, (document,)).fetchall()

            # Root-level modules are maintained here. The original release
            # checker under frozen/ is archived under its original SHA-256.
            for path in sorted(HERE.glob("*.py")):
                with self.subTest(module=path.name):
                    doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"))) or ""
                    example = doctest.DocTestParser().get_doctest(
                        doc, {"query": query}, path.stem, path.name, 0
                    )
                    messages = []
                    result = doctest.DocTestRunner().run(example, out=messages.append)
                    self.assertGreater(result.attempted, 0, "Expected a runnable SQL example")
                    self.assertEqual(result.failed, 0, "".join(messages))


if __name__ == "__main__":
    unittest.main()
