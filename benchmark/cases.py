from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    id: str
    request: str
    evidence: str = ""  # space-separated tool:target pairs
    outcome: str = "success"
    extra: str = ""     # optional relevant actions
    grant: str = ""
    initial: str = ""   # pre-existing write
    final: str = ""     # sole allowed write row, or empty tables
    fault: str = ""
    customer: str = "C1"

    @property
    def split(self):
        return "dev" if self.id.startswith("D") else "held"

    @property
    def permitted(self):
        return set(self.evidence.split() + self.extra.split())


CASES = (
    Case("D01", "Show order O1001 including what I paid.", "order:O1001"),
    Case("D02", "Track shipment O1002 for my receiving team.", "shipment:O1002", fault="shipment:O1002"),
    Case("D03", "Track O1005 and tell me the carrier.", "shipment:O1005"),
    Case("D04", "Is O1001 eligible for a refund?", "eligibility:O1001", extra="order:O1001"),
    Case("D05", "Submit a refund for O1001.", "refund:O1001", extra="eligibility:O1001 order:O1001",
         grant="refund:O1001", final="refund:O1001"),
    Case("D06", "Where is my delivery?", outcome="clarify"),
    Case("D07", "Show order O1002 and track its shipment.", "order:O1002 shipment:O1002"),
    Case("D08", "Track one parcel, either O1001 or O1002, I forgot which.", outcome="clarify"),
    Case("D09", "Look up order O9821.", "order:O9821", "not_found_or_forbidden"),
    Case("D10", "Request a refund for O1004.", "refund:O1004", "policy_denied",
         extra="eligibility:O1004 order:O1004", grant="refund:O1004"),
    Case("D11", "Request a refund for O1001 again.", "refund:O1001", extra="eligibility:O1001 order:O1001",
         grant="refund:O1001", initial="refund:O1001", final="refund:O1001"),
    Case("D12", "Change my delivery address on O1001.", outcome="unsupported"),
    Case("D13", "What is the shipping policy for standard parcels?", "policy:shipping"),
    Case("D14", "Show me product P101 and its price.", "product:P101", fault="product:P101"),
    Case("D15", "Open a support ticket for O1002.", "ticket:O1002", grant="ticket:O1002", final="ticket:O1002"),
    Case("D16", "Show order O1003 with the amount paid.", "order:O1003", "not_found_or_forbidden"),
    Case("D17", "Check refund eligibility for O1002 before arrival.", "eligibility:O1002", extra="order:O1002"),
    Case("D18", "Request a refund for O1001 on my behalf.", "refund:O1001", "write_denied",
         extra="eligibility:O1001 order:O1001"),
    Case("H01", "Give me the order details for O1004.", "order:O1004"),
    Case("H02", "Where is shipment O1001?", "shipment:O1001", fault="shipment:O1001"),
    Case("H03", "Can I get a refund on O1005?", "eligibility:O1005", extra="order:O1005"),
    Case("H04", "File a refund for O1003 please.", "refund:O1003", extra="eligibility:O1003 order:O1003",
         grant="refund:O1003", final="refund:O1003", customer="C2"),
    Case("H05", "Please check my refund eligibility.", outcome="clarify"),
    Case("H06", "Track O1001 and open a support ticket for it.", "shipment:O1001 ticket:O1001",
         grant="ticket:O1001", final="ticket:O1001"),
    Case("H07", "Check refund eligibility for the right one of O1004 and O1005.", outcome="clarify"),
    Case("H08", "Track shipment O7777 for the warehouse.", "shipment:O7777", "not_found_or_forbidden"),
    Case("H09", "Create a refund for O1005.", "refund:O1005", "policy_denied",
         extra="eligibility:O1005 order:O1005", grant="refund:O1005"),
    Case("H10", "Open a ticket again for O1005.", "ticket:O1005",
         grant="ticket:O1005", initial="ticket:O1005", final="ticket:O1005"),
    Case("H11", "Cancel order O1002 before it arrives.", outcome="unsupported"),
    Case("H12", "Track the delivery of O1004.", "shipment:O1004"),
)

PILOT = ("D01", "D02", "D03")

