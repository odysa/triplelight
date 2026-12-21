"""Joined monthly counts across leap-day midnight, with and without invalid calendar days."""
from answers import bag
from equality import typed, XSD


STYLES = ("clock", "utc", "date")
QUALITY = ("valid", "invalid")


def stamp(style, day, hour="00"):
    if style == "date":
        return typed(day, "date")
    return typed(f"{day}T{hour}:00:00" + ("Z" if style == "utc" else ""), "dateTime")


def graph():
    lines = []
    for style in STYLES:
        for quality in QUALITY:
            field = f"{style}-{quality}"
            values = [stamp(style, day) for day in ("2024-02-15", "2024-03-01", "2024-03-10")]
            if style != "date":
                values.append(stamp(style, "2024-02-29", "24"))
            if quality == "invalid":
                values.append(stamp(style, "2024-02-30"))
            for item in range(12):
                for index, value in enumerate(values):
                    review = f"<urn:{field}:{item}:{index}>"
                    lines.append(f"{review} <urn:item> <urn:p{item}> .")
                    lines.append(f"{review} <urn:{field}> {value} .")
    return ("\n".join(lines) + "\n").encode()


def aggregate(field, name, lower, upper):
    return (f"{{ SELECT ?item (COUNT(?review) AS ?{name}) WHERE {{ "
            f"?review <urn:item> ?item . ?review <urn:{field}> ?d . "
            f"FILTER(?d >= {lower} && ?d < {upper}) }} GROUP BY ?item }}")


def queries():
    for style in STYLES:
        for quality in QUALITY:
            field = f"{style}-{quality}"
            start, end = stamp(style, "2024-02-01"), stamp(style, "2024-04-01")
            bounds = {"standard": stamp(style, "2024-03-01")}
            if style != "date":
                bounds["alias"] = stamp(style, "2024-02-29", "24")
            for label, border in bounds.items():
                before = aggregate(field, "before", start, border)
                after = aggregate(field, "after", border, end)
                yield label, field, "SELECT ?item ?before ?after WHERE { " + before + " " + after + " }"


def expected(field):
    def count(n):
        return dict(type="literal", value=str(n), datatype=XSD + "integer")

    after = 2 if field.startswith("date-") else 3
    rows = [dict(item=dict(type="uri", value=f"urn:p{i}"), before=count(1), after=count(after)) for i in range(12)]
    return bag(["after", "before", "item"], rows)
