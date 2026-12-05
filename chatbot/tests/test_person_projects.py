import unittest
from unittest.mock import patch

from services.analytics.person_projects import assigned_project_summary


PROFILE = {"id": "507e3b7e-1c51-5467-bddf-cb7f53d811cf"}
PERSON = {"id": "391d3398-ce3b-5ea6-ab77-ad7ab99d907c", "display_name": "Rahul Sharma"}
PROJECT = {"id": "6a04ab5e-be03-5e64-9df8-76989e457159", "name": "GRR Demo A — Delivery"}


class PersonProjectsTests(unittest.TestCase):
    def test_project_name_comes_from_authorized_directory_counts_from_sql(self):
        result = {"columns": ["project_id", "status", "count"],
                  "rows": [[PROJECT["id"], "done", 6]], "may_be_truncated": False}
        with patch("services.analytics.person_projects.execute_readonly_query", return_value=result) as query:
            answer = assigned_project_summary(
                "Which project has Rahul Sharma been working in?",
                profile=PROFILE, projects=[PROJECT], people=[PERSON],
            )
        self.assertIn(PROJECT["name"], answer["response"])
        self.assertIn("6 done", answer["response"])
        self.assertIn("None of those tickets is open", answer["response"])
        sql = query.call_args.args[0]
        self.assertIn("a.valid_to IS NULL", sql)
        self.assertIn("COUNT(DISTINCT w.id)", sql)
        self.assertNotIn("people.projects", sql)

    def test_unqualified_ticket_count_does_not_use_person_path(self):
        with patch("services.analytics.person_projects.execute_readonly_query") as query:
            answer = assigned_project_summary(
                "How many tickets are done?", profile=PROFILE, projects=[PROJECT], people=[PERSON]
            )
        self.assertIsNone(answer)
        query.assert_not_called()

    def test_no_visible_assignments_does_not_claim_no_membership(self):
        result = {"columns": ["project_id", "status", "count"], "rows": [], "may_be_truncated": False}
        with patch("services.analytics.person_projects.execute_readonly_query", return_value=result):
            answer = assigned_project_summary(
                "What project is Rahul Sharma on?", profile=PROFILE, projects=[PROJECT], people=[PERSON]
            )
        self.assertIn("does not establish whether they are a project member", answer["response"])


if __name__ == "__main__":
    unittest.main()
