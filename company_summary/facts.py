"""Turn registry fields into short statements that can be traced to the record."""

from collections import Counter
from decimal import Decimal

from app.main import Case, Company, FinancialYear

OPEN_STATUSES = ("Pending", "Judgment entered")


def money(value: int | Decimal) -> str:
    magnitude = abs(value)
    amount = f"{magnitude:,.0f}" if magnitude == int(magnitude) else f"{magnitude:,.2f}"
    return f"{'-' if value < 0 else ''}RM{amount}"


def join_words(items: list[str]) -> str:
    return " and ".join(items) if len(items) <= 2 else ", ".join(items[:-1]) + ", and " + items[-1]


def financial_line(years: list[FinancialYear]) -> str:
    if not years:
        return "No financial statements are provided in this record."

    latest = years[-1]
    figures = latest.statements
    revenue, profit, cash_flow = (figures.get(key) for key in ("revenue", "profitAfterTax", "operatingCashFlow"))
    reported = []
    if revenue is not None:
        reported.append(f"revenue was {money(revenue)}")
    if profit is not None:
        label = "an after-tax loss of" if profit < 0 else "after-tax profit of"
        reported.append(f"the company reported {label} {money(abs(profit))}")
    if cash_flow is not None:
        label = "outflow" if cash_flow < 0 else "inflow" if cash_flow > 0 else "flow"
        reported.append(f"operating cash {label} was {money(abs(cash_flow))}")
    fiscal_year = f"FY{latest.financial_year}"
    if reported:
        content = f"In {fiscal_year}, {join_words(reported)}."
    else:
        content = f"The {fiscal_year} record omits revenue, after-tax profit and operating cash flow."

    if len(years) == 1:
        content += " Only one financial year is available."
    elif years[-1].financial_year - years[0].financial_year + 1 != len(years):
        available = [f"FY{year.financial_year}" for year in years]
        content += f" Only {join_words(available)} are provided."

    exceptions = [f"FY{year.financial_year} ({year.audit.opinion})" for year in years if year.audit.opinion != "Unqualified"]
    if exceptions:
        content += f" The record flags {join_words(exceptions)}."
    return content


def case_line(cases: list[Case]) -> str:
    if not cases:
        return "No court cases are listed in this record."

    case_count = "1 case" if len(cases) == 1 else f"{len(cases)} cases"
    parts = [f"The record lists {case_count}."]
    has_current_cases = False
    for role in ("defendant", "plaintiff"):
        counts = Counter(case.status for case in cases if case.role == role)
        if not counts:
            continue
        pending = counts["Pending"]
        judgments = counts["Judgment entered"]
        details = []
        if pending:
            details.append(f"{pending} pending")
        if judgments:
            details.append(f'{judgments} marked "Judgment entered"')
        if details:
            has_current_cases = True
            parts.append(f"As {role}, it has {join_words(details)}.")
        else:
            outcomes = join_words([f"{n} {status.lower()}" for status, n in sorted(counts.items())])
            parts.append(f"As {role}, it has {outcomes}.")

    pending_defendant = [case for case in cases if case.role == "defendant" and case.status == "Pending"]
    if pending_defendant:
        claimed = sum((Decimal(str(case.claim_amount)) for case in pending_defendant), Decimal(0))
        parts.append(f"Pending defendant cases list claims totaling {money(claimed)}.")
    if not has_current_cases:
        parts.append("The record lists no pending cases or judgments entered.")
    return " ".join(parts)


def evidence(company: Company) -> tuple[dict[str, str], dict[str, str]]:
    """Build required summary lines and a small menu of optional review details."""
    profile = company.profile
    years = sorted(company.financials.years, key=lambda year: year.financial_year)
    cases = company.litigation.cases
    shareholders = company.relationships.shareholders
    largest = max(shareholders, key=lambda holder: holder.percentage, default=None)
    directors = company.relationships.directors
    required = {
        "Profile": f"Listed in {profile.state} with status **{profile.status}**. "
        f'The recorded business activity is "{profile.nature_of_business}".',
        "Financials": financial_line(years),
        "Ownership": (
            f"The largest listed shareholder is {largest.name} ({largest.percentage:g}%)."
            if largest
            else "No shareholders are listed in this record."
        ),
        "Court cases": case_line(cases),
    }

    optional = {}
    if largest and largest.type == "individual" and any(person.name == largest.name for person in directors):
        optional["director_overlap"] = f"{largest.name} is also listed as a director."
    elif largest and largest.type == "company":
        optional["corporate_holder"] = f"{largest.name} is listed as a corporate shareholder."

    if len(years) >= 2:
        previous, latest = years[-2:]
        start, end = previous.statements.get("revenue"), latest.statements.get("revenue")
        if start is not None and end is not None and start != end:
            direction = "rose" if end > start else "fell"
            optional["revenue_change"] = (
                f"Revenue {direction} from {money(start)} in FY{previous.financial_year} "
                f"to {money(end)} in FY{latest.financial_year}."
            )
    if years:
        latest = years[-1]
        quick = latest.ratios_and_metrics.get("liquidityAndCashFlow", {}).get("quickRatio")
        if quick is not None:
            optional["quick_ratio"] = f"The FY{latest.financial_year} quick ratio was {quick:g}."

    open_defendant = [case for case in cases if case.role == "defendant" and case.status in OPEN_STATUSES]
    if open_defendant:
        largest_case = max(open_defendant, key=lambda case: case.claim_amount)
        optional["defendant_case"] = (
            f"{largest_case.case_number} is a defendant case marked "
            f'"{largest_case.status}", with a stated claim of {money(Decimal(str(largest_case.claim_amount)))}.'
        )
    return required, optional
