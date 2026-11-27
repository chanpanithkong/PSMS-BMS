"""Pure loan arithmetic; callers supply the policy and the business dates."""
from calendar import isleap, monthrange
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

D = Decimal


def rounded(amount, increment, rounding=ROUND_HALF_UP):
    if increment <= 0:
        raise ValueError("Positive rounding increment required")
    return (amount / increment).quantize(D(1), rounding=rounding) * increment


def interest(principal, rate, start, end, method, *, period_days=30,
             minimum_days=0, actual_actual=False, prorate=False):
    if end < start or min(principal, rate, minimum_days) < 0 or period_days <= 0:
        raise ValueError("Invalid accrual interval or policy")
    days = max((end - start).days, minimum_days)
    if method == "M1":
        if not actual_actual:
            return principal * rate * days / 365
        cursor, stop = start, start + timedelta(days=days)
        fraction = D(0)
        while cursor < stop:
            cutoff = min(stop, date(cursor.year + 1, 1, 1))
            fraction += D((cutoff - cursor).days) / (366 if isleap(cursor.year) else 365)
            cursor = cutoff
        return principal * rate * fraction
    if method == "M2":
        return principal * rate * days / period_days
    if method == "M3":
        return principal * rate * ((days + period_days - 1) // period_days)
    if method == "M4":
        return principal * rate * min(days, period_days) / period_days if prorate else principal * rate
    raise ValueError("Unsupported interest method")


def allocate(amount, balances, order):
    if set(order) != set(balances) or len(order) != len(balances):
        raise ValueError("Allocation order must include each component once")
    if min(amount, *balances.values()) < 0 or amount > sum(balances.values()):
        raise ValueError("Invalid payment or balances")
    result = {}
    for component in order:
        result[component] = min(amount, balances[component])
        amount -= result[component]
    return result


def overdue(principal, daily_rate, grace_end, as_of):
    return principal * daily_rate * max(0, (as_of - grace_end).days)


def renew_amount(principal, interest_due, fee, reduction, *, capitalize=False):
    if min(principal, interest_due, fee, reduction) < 0 or reduction > principal:
        raise ValueError("Invalid renewal amounts")
    capitalized = interest_due if capitalize else D(0)
    return interest_due - capitalized + fee + reduction, principal - reduction + capitalized


def month_maturity(start, months):
    if months <= 0:
        raise ValueError("Positive term required")
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    return date(year, month + 1, min(start.day, monthrange(year, month + 1)[1]))
