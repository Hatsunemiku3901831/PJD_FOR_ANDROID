import tempfile
import unittest
from pathlib import Path

from tools import check_index

CARD = """# {task} title

**启动条件**：{start}。**路**：电脑。

## 写入范围
## 要求
## 判据
## 自验
## 退路
## 执行记录
"""


class PlanTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, before = Path(folder.name), check_index.ROOT
        check_index.ROOT = self.root
        self.addCleanup(setattr, check_index, "ROOT", before)
        (self.root / "cards").mkdir()
        self.card("A1", "骨架已提交")
        self.card("A2", "A1")

    def test_a_matching_plan_passes(self):
        self.assertEqual(self.errors(("A1", "骨架已提交"), ("A2", "A1")), [])

    def test_a_start_condition_must_match_its_card(self):
        self.assertEqual(self.errors(("A1", "骨架已提交"), ("A2", "骨架已提交")),
                         ["cards/A2.md: the start condition differs from PLAN.md"])

    def test_unknown_and_circular_start_conditions(self):
        self.card("A1", "A2")
        self.card("A2", "A1、B9")
        said = self.errors(("A1", "A2"), ("A2", "A1、B9"))
        self.assertIn("PLAN.md: A2 starts after B9, which has no row", said)
        self.assertIn("PLAN.md: start conditions form a cycle: A1 A2 A1", said)

    def test_a_card_without_a_row_and_a_long_record(self):
        self.card("A2", "A1", record="line\n" * 41)
        self.card("A3", "A1")
        said = self.errors(("A1", "骨架已提交"), ("A2", "A1"))
        self.assertIn("cards/A3.md has no row in PLAN.md", said)
        self.assertIn("cards/A2.md: the record is over 40 lines, move the data to a report", said)

    def test_a_badly_written_row_is_not_ignored(self):
        plan = "- [ ] **A1** [t](cards/A1.md)。启动：骨架已提交。\n- [ ] A2 [t](cards/A2.md)\n"
        self.assertIn("1 rows are not written as", list(check_index.plan_errors(plan))[0])

    def test_links_to_pages_that_are_not_published(self):
        local = ["../PLAN.md", "../../HANDOFF2.md", "../local/research/a.md", "../private/a.txt"]
        self.assertEqual([t for t in [*local, "../PLANS.md", "cards/host.md", "formats/README.md"]
                          if check_index.LOCAL.search(t)], local)

    def card(self, task, start, record=""):
        (self.root / f"cards/{task}.md").write_text(CARD.format(task=task, start=start) + record, "utf-8")

    def errors(self, *rows):
        plan = "".join(f"- [ ] **{task}** [t](cards/{task}.md)。启动：{start}。\n" for task, start in rows)
        return list(check_index.plan_errors(plan))


if __name__ == "__main__":
    unittest.main()
