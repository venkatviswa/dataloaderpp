"""Load Advisor service (INT-041): advice for a scenario, offline or from a read-only org.

The review of a finished job's failures and its optional past-failure summaries (INT-131)
live in ``application.jobs.failure_review``: they read a job's results, and no advisor
module may reach the jobs or plans services (ADV-09)."""

from dataloaderpp.application.advisor.service import AdvisorService, DescribeReader

__all__ = ["AdvisorService", "DescribeReader"]
