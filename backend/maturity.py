from datetime import timedelta


def maturity_condition(as_of, maturity, grace_days):
    if as_of < maturity:
        return "CURRENT"
    if as_of == maturity:
        return "MATURED"
    if as_of <= maturity + timedelta(days=grace_days):
        return "GRACE"
    return "OVERDUE"
