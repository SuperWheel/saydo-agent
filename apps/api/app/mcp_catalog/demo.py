"""Replay business handoffs. Every downstream selection uses an upstream result."""
from .catalog import call, describe


def _step(name, **updates):
    arguments = {**describe(name)["example_input"], **updates}
    return {"tool": name, "arguments": arguments, "result": call(name, arguments)["result"]}


def demonstrate():
    lunch = _step("calendar.lunch_deadline")
    cutoff = lunch["result"]["deliver_before"]
    menu = _step("food.lunch_options", deliver_before=cutoff, as_of=cutoff[:10] + "T12:00:00+08:00",
                 budget_fen=4000)
    meal = menu["result"]["eligible"][0]
    price = _step("food.price_breakdown", item_ref=meal["item_ref"], quantity=1)

    brief = _step("calendar.trip_brief")
    trip = brief["result"]
    tickets = _step("travel.compare_modes", date=trip["date"], arrive_by=trip["arrive_by"],
                    budget_fen=38000)
    rail = next(opt for opt in tickets["result"]["options"] if opt["mode"] == "rail")
    transfer = _step("map.venue_estimate", mode=rail["mode"], destination=trip["destination"],
                     arrive_at=rail["arrive_at"])
    arrival = _step("travel.door_arrival", arrive_at=rail["arrive_at"],
                    transfer_minutes=transfer["result"]["transfer_minutes"])

    choices = _step("shop.walking_shortlist")
    sku = choices["result"]["items"][0]["sku"]
    basket = _step("shop.price_breakdown", sku=sku, quantity=1)
    month = _step("calendar.month_bounds", date="2026-11-28")
    bills = _step("utility.period_bills", household_ref="HH-E",
                  period=month["result"]["start_date"][:7])
    selected = bills["result"]["bills"][0]
    bill = _step("utility.prepare_bill_payment", bill_ref=selected["bill_ref"], version=selected["version"])
    return {"午休点餐": [lunch, menu, price], "出差到会场": [brief, tickets, transfer, arrival],
            "网购选款": [choices, basket], "水电缴费准备": [month, bills, bill]}
