import unittest

from app.services.rag_manager import (
    clear_task_indexes,
    get_repository_index,
    register_repository_index,
)


class TestRagManager(unittest.TestCase):
    def tearDown(self):
        clear_task_indexes("task-a")
        clear_task_indexes("task-b")

    def test_indexes_are_scoped_by_task_and_repository(self):
        first = object()
        second = object()
        register_repository_index("task-a", "api", first)
        register_repository_index("task-a", "web", second)

        self.assertIs(get_repository_index("task-a", "api"), first)
        self.assertIs(get_repository_index("task-a", "web"), second)
        self.assertIsNone(get_repository_index("task-b", "api"))

    def test_clear_removes_only_the_requested_task(self):
        first = object()
        second = object()
        register_repository_index("task-a", "api", first)
        register_repository_index("task-b", "api", second)

        clear_task_indexes("task-a")

        self.assertIsNone(get_repository_index("task-a", "api"))
        self.assertIs(get_repository_index("task-b", "api"), second)


if __ __name__ == "__main__":
    unittest.main()
