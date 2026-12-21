from qflow_app.persistence.accounts import AccountRecords
from qflow_app.persistence.community import CommunityRecords
from qflow_app.persistence.connectors import ConnectorRecords
from qflow_app.persistence.deliveries import DeliveryRecords
from qflow_app.persistence.history import HistoryRecords
from qflow_app.persistence.issues import IssueRecords
from qflow_app.persistence.projects import ProjectRecords


class SnapshotStore(
    HistoryRecords,
    IssueRecords,
    ConnectorRecords,
    DeliveryRecords,
    CommunityRecords,
    AccountRecords,
    ProjectRecords,
):
    """Compatibility facade: one transaction policy, domain-specific repositories."""
