import copy
import math
import re
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
import xml.etree.ElementTree as ET
from pathlib import Path

TEMPLATE_DIR = Path(__file__).parent / "templates"

PACKAGE_TYPES = {
    "CT": "Cartons",
    "CTN": "Cartons",
    "CARTON": "Cartons",
    "CARTONS": "Cartons",
    "PK": "Packages",
    "PACKAGE": "Packages",
    "PACKAGES": "Packages",
    "BX": "Boxes",
    "BOX": "Boxes",
    "BL": "Bales",
    "BALE": "Bales",
    "PL": "Pallets",
    "PALLET": "Pallets",
    "NE": "Unpacked or unpackaged",
    "UNPACKED": "Unpacked or unpackaged",
}


def _load_template(name: str):
    return ET.parse(TEMPLATE_DIR / name)


TEMPLATES = {
    name: _load_template(name)
    for name in (
        "asycuda_header.xml",
        "asycuda_item.xml",
        "asycuda_container.xml",
        "asycuda_vehicle.xml",
    )
}


def _clean(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _num(value) -> str:
    """Normalise values such as '60,450.00 KGM' to '60450.00' for ASYCUDA."""
    text = _clean(value).replace(",", "")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return ""
    number = match.group(0)
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    return number


def _set(parent, path: str, value) -> None:
    text = _clean(value)
    if not text:
        return
    element = parent.find(path)
    if element is None:
        return
    for child in list(element):
        if child.tag == "null":
            element.remove(child)
    element.text = text


def _set_num(parent, path: str, value) -> None:
    _set(parent, path, _num(value))


def _date(value) -> str:
    text = _clean(value).split(" ")[0]
    if not text:
        return ""
    for fmt in (
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%m/%d/%Y",
        "%d/%m/%y",
        "%m/%d/%y",
        "%Y/%m/%d",
    ):
        try:
            parsed = datetime.strptime(text, fmt)
            return f"{parsed.month}/{parsed.day}/{parsed:%y}"
        except ValueError:
            continue
    return text


def _multiply(value, rate) -> str:
    amount = _num(value)
    if not amount:
        return ""
    factor = _num(rate)
    if not factor:
        return amount
    try:
        result = Decimal(amount) * Decimal(factor)
    except InvalidOperation:
        return amount
    return format(result.normalize(), "f")


def _party(value) -> dict:
    if isinstance(value, dict):
        return value
    return {"name": _clean(value)}


def _country_name(code: str) -> str:
    return code


def _package_type(item: dict) -> tuple[str, str]:
    raw = _clean(item.get("package_type"))
    packages = _clean(item.get("packages")) or _clean(item.get("cartons"))
    key = raw.upper()
    if key in PACKAGE_TYPES:
        return key, PACKAGE_TYPES[key]
    if packages:
        return "CT", PACKAGE_TYPES["CT"]
    return "NE", PACKAGE_TYPES["NE"]


def _root_id(data: dict) -> str:
    source = _clean(data.get("declaration_number")) or _clean(
        data.get("doc_number")
    )
    digits = re.sub(r"\D", "", source)
    if digits:
        return digits[:12]
    return str(uuid.uuid4().int % 10**9)


def _fill_header(root, data: dict, doc_type: str, items: list) -> None:
    root.set("id", _root_id(data))

    flow = _clean(data.get("flow")).upper()
    if flow not in ("I", "E"):
        flow = "E" if "EXPORT" in (doc_type or "").upper() else "I"

    declaration_date = _date(
        _clean(data.get("declaration_date")) or _clean(data.get("date"))
    )
    declaration_number = _clean(data.get("declaration_number")) or _clean(
        data.get("doc_number")
    )
    invoice_number = _clean(data.get("invoice_number")) or _clean(
        data.get("doc_number")
    )
    invoice_date = _date(
        _clean(data.get("invoice_date")) or _clean(data.get("date"))
    )
    currency = _clean(data.get("currency")).upper()
    exchange_rate = _num(data.get("exchange_rate")) or "1"
    total_value = _num(data.get("total_value"))
    national_total = _multiply(total_value, exchange_rate)
    total_packages = _num(data.get("total_cartons"))
    if not total_packages:
        total_packages = _num(
            sum(float(_num(i.get("packages")) or 0) for i in items)
        )

    exporter = _party(data.get("exporter"))
    importer = _party(data.get("importer")) or _party(data.get("consignee"))
    declarant = _party(data.get("declarant"))

    office_code = _clean(data.get("office_code"))
    office_name = _clean(data.get("office_name"))

    _set(root, ".//Property/Sad_flow", flow)
    _set(root, ".//Property/Forms/Number_of_the_form", "1")
    _set(
        root,
        ".//Property/Forms/Total_number_of_forms",
        str(max(1, math.ceil(len(items) / 5))),
    )
    _set(root, ".//Property/Nbers/Total_number_of_items", str(len(items)))
    _set(root, ".//Property/Nbers/Total_number_of_packages", total_packages)
    _set(root, ".//Property/Date_of_declaration", declaration_date)
    _set(root, ".//Property/Selected_page", "1")

    _set(
        root,
        ".//Identification/Office_segment/Customs_clearance_office_code",
        office_code,
    )
    _set(
        root,
        ".//Identification/Office_segment/Customs_Clearance_office_name",
        office_name,
    )
    _set(root, ".//Identification/Type/Type_of_declaration", "IM" if flow == "I" else "EX")
    _set(root, ".//Identification/Type/Declaration_gen_procedure_code", "4")
    _set(
        root,
        ".//Identification/Manifest_reference_number",
        data.get("bl_number"),
    )
    _set(root, ".//Identification/Registration/Serial_number", flow)
    _set(root, ".//Identification/Registration/Number", declaration_number)
    _set(root, ".//Identification/Registration/Date", declaration_date)

    _set(
        root,
        ".//Traders/Exporter/Exporter_code",
        exporter.get("code"),
    )
    _set(
        root,
        ".//Traders/Exporter/Exporter_name",
        _party_name(exporter),
    )
    _set(
        root,
        ".//Traders/Consignee/Consignee_code",
        importer.get("code"),
    )
    _set(
        root,
        ".//Traders/Consignee/Consignee_name",
        _party_name(importer),
    )

    _set(root, ".//Declarant/Declarant_code", declarant.get("code"))
    _set(root, ".//Declarant/Declarant_name", _party_name(declarant))
    _set(
        root,
        ".//Declarant/Declarant_representative",
        data.get("declarant_representative"),
    )
    _set(root, ".//Declarant/Reference/Number", declaration_number)

    exporter_country = _clean(exporter.get("country_code"))
    importer_country = _clean(importer.get("country_code"))
    _set(root, ".//General_information/Country/Export/Export_country_code", exporter_country)
    _set(
        root,
        ".//General_information/Country/Export/Export_country_name",
        exporter.get("country_name") or _country_name(exporter_country),
    )
    _set(
        root,
        ".//General_information/Country/Destination/Destination_country_code",
        importer_country,
    )
    _set(
        root,
        ".//General_information/Country/Destination/Destination_country_name",
        importer.get("country_name") or _country_name(importer_country),
    )
    first_origin = ""
    for item in items:
        first_origin = _clean(item.get("origin_country_name")) or _clean(
            item.get("origin_country_code")
        )
        if first_origin:
            break
    _set(
        root,
        ".//General_information/Country/Country_of_origin_name",
        first_origin or exporter.get("country_name") or exporter_country,
    )
    _set(root, ".//General_information/Value_details", "0")
    _set(root, ".//General_information/CAP", "0")

    vessel = _clean(data.get("vessel"))
    voyage = _clean(data.get("voyage"))
    transport_identity = " ".join(part for part in (vessel, voyage) if part)
    transport_mode = _num(data.get("transport_mode")) or "1"
    _set(
        root,
        ".//Transport/Means_of_transport/Departure_arrival_information/Identity",
        transport_identity,
    )
    _set(
        root,
        ".//Transport/Means_of_transport/Departure_arrival_information/Nationality",
        exporter_country,
    )
    _set(
        root,
        ".//Transport/Means_of_transport/Border_information/Identity",
        transport_identity,
    )
    _set(
        root,
        ".//Transport/Means_of_transport/Border_information/Nationality",
        exporter_country,
    )
    _set(
        root,
        ".//Transport/Means_of_transport/Border_information/Mode",
        transport_mode,
    )
    _set(root, ".//Transport/Means_of_transport/Inland_mode_of_transport", "3")
    _set(root, ".//Transport/Container_flag", "true" if data.get("containers") else "false")
    _set(root, ".//Transport/Delivery_terms/Code", data.get("incoterm"))
    _set(root, ".//Transport/Delivery_terms/Place", data.get("incoterm_place"))
    _set(root, ".//Transport/Border_office/Code", office_code)
    _set(root, ".//Transport/Border_office/Name", office_name)
    _set(root, ".//Transport/Place_of_loading/Code", data.get("port_of_loading"))
    _set(root, ".//Transport/Place_of_loading/Name", data.get("port_of_loading"))
    _set(root, ".//Transport/Location_of_goods", "CCA")

    _set(root, ".//Financial/Financial_transaction/code1", "1")
    _set(root, ".//Financial/Financial_transaction/code2", "0")
    _set(root, ".//Financial/Total_invoice", total_value)
    _set(root, ".//Financial/Guarantee/Amount", "0")

    _set(root, ".//Valuation/Calculation_working_mode", "0")
    _set_num(root, ".//Valuation/Weight/Gross_weight", data.get("total_gross_weight"))
    _set(root, ".//Valuation/Total_cost", "0")
    _set(root, ".//Valuation/Total_CIF", national_total)
    _set(root, ".//Valuation/Gs_Invoice/Amount_national_currency", national_total)
    _set(root, ".//Valuation/Gs_Invoice/Amount_foreign_currency", total_value)
    _set(root, ".//Valuation/Gs_Invoice/Currency_code", currency)
    _set(root, ".//Valuation/Gs_Invoice/Currency_rate", exchange_rate)
    _set(root, ".//Valuation/Total/Total_invoice", total_value)
    _set_num(root, ".//Valuation/Total/Total_weight", data.get("total_gross_weight"))


def _party_name(party: dict) -> str:
    name = _clean(party.get("name"))
    address = _clean(party.get("address"))
    if name and address:
        return f"{name}\n{address}"
    return name or address


def _fill_container(root, container: dict, item: dict) -> None:
    packages, package_code = _package_type(item)
    _set(root, ".//Item_Number", container.get("item_no") or item.get("item_no"))
    _set(root, ".//Container_identity", container.get("number"))
    _set(root, ".//Container_type", container.get("type"))
    _set(root, ".//Empty_full_indicator", "F")
    _set_num(root, ".//Gross_weight", container.get("gross_weight"))
    _set(
        root,
        ".//Goods_description",
        container.get("description") or item.get("description"),
    )
    _set(root, ".//Packages_type", container.get("package_type") or package_code)
    _set(root, ".//Packages_number", container.get("packages") or packages)
    _set_num(
        root,
        ".//Packages_weight",
        container.get("gross_weight") or item.get("gross_weight"),
    )


def _fill_item(root, item: dict, data: dict) -> None:
    description = _clean(item.get("description"))
    hs_code = re.sub(r"\D", "", _clean(item.get("hs_code")))
    commodity_code = hs_code[:8]
    precision_1 = hs_code[8:10] or ("00" if commodity_code else "")
    packages = _clean(item.get("packages")) or _clean(item.get("cartons"))
    package_code, package_name = _package_type(item)
    origin_code = _clean(item.get("origin_country_code"))
    if not origin_code:
        origin_code = _clean(_party(data.get("exporter")).get("country_code"))
    currency = _clean(item.get("currency")).upper() or _clean(
        data.get("currency")
    ).upper()
    exchange_rate = _num(data.get("exchange_rate")) or "1"
    total_value = _num(item.get("total_value"))
    invoice_number = _clean(data.get("invoice_number")) or _clean(
        data.get("doc_number")
    )
    invoice_date = _date(
        _clean(data.get("invoice_date")) or _clean(data.get("date"))
    )
    bl_number = _clean(data.get("bl_number"))
    unit_price = _num(item.get("unit_price"))
    national_value = _multiply(total_value, exchange_rate)

    attached = root.find(".//Attached_documents")
    if attached is not None:
        if invoice_number or invoice_date or description:
            _set(attached, ".//Attached_document_code", "IV01")
            _set(attached, ".//Attached_document_name", "Commercial Invoice")
            _set(attached, ".//Attached_document_reference", invoice_number)
            _set(attached, ".//Attached_document_date", invoice_date)
            _set(attached, ".//Attached_document_from_rule", "1")
        else:
            root.remove(attached)

    _set(root, ".//Packages/Number_of_packages", packages)
    marks = _clean(item.get("marks")).splitlines()
    _set(root, ".//Packages/Marks1_of_packages", marks[0] if marks else "")
    _set(
        root,
        ".//Packages/Marks2_of_packages",
        marks[1] if len(marks) > 1 else "",
    )
    _set(root, ".//Packages/Kind_of_packages_code", package_code)
    _set(root, ".//Packages/Kind_of_packages_name", package_name)

    _set(root, ".//IncoTerms/Code", data.get("incoterm"))
    _set(root, ".//IncoTerms/Place", data.get("incoterm_place"))

    _set(root, ".//Tarification/HScode/Commodity_code", commodity_code)
    _set(root, ".//Tarification/HScode/Precision_1", precision_1)
    _set(root, ".//Tarification/Extended_customs_procedure", "4000")
    _set(root, ".//Tarification/National_customs_procedure", "000")
    _set(root, ".//Tarification/Supplementary_unit/Suppplementary_unit_code", "NAR")
    _set(
        root,
        ".//Tarification/Supplementary_unit/Suppplementary_unit_name",
        "Number of articles",
    )
    _set(
        root,
        ".//Tarification/Supplementary_unit/Suppplementary_unit_quantity",
        _num(item.get("quantity")) or packages,
    )
    _set(root, ".//Tarification/Item_price", unit_price)
    _set(root, ".//Tarification/Valuation_method_code", "9")
    _set(root, ".//Tarification/Value_item", "0+0+0+0-0")

    _set(root, ".//Goods_description/Country_of_origin_code", origin_code)
    _set(root, ".//Goods_description/Description_of_goods", description)
    _set(root, ".//Goods_description/Commercial_Description", description)
    _set(root, ".//Previous_doc/Summary_declaration", bl_number)
    _set(root, ".//Free_text_1", f"INV/PL: {invoice_number} {invoice_date}".strip())

    _set_num(root, ".//Valuation_item/Weight_itm/Gross_weight_itm", item.get("gross_weight"))
    _set_num(root, ".//Valuation_item/Weight_itm/Net_weight_itm", item.get("net_weight"))
    _set(root, ".//Valuation_item/Total_cost_itm", "0")
    _set(root, ".//Valuation_item/Total_CIF_itm", national_value)
    _set(root, ".//Valuation_item/Rate_of_adjustement", "1")
    _set(root, ".//Valuation_item/Statistical_value", national_value)
    _set(
        root,
        ".//Valuation_item/Item_Invoice/Amount_national_currency",
        national_value,
    )
    _set(
        root,
        ".//Valuation_item/Item_Invoice/Amount_foreign_currency",
        total_value,
    )
    _set(root, ".//Valuation_item/Item_Invoice/Currency_code", currency)
    _set(root, ".//Valuation_item/Item_Invoice/Currency_rate", exchange_rate)
    item_count = len(data.get("items") or [])
    if item_count > 1:
        coefficient = (Decimal(1) / Decimal(item_count)).quantize(
            Decimal("0.000001")
        )
        _set(
            root,
            ".//Valuation_item/Alpha_coeficient_of_apportionment",
            format(coefficient, "f").rstrip("0").rstrip("."),
        )


def _fill_vehicle(root, vehicle: dict, index: int) -> None:
    _set(root, ".//Vehicle_document_item_number", vehicle.get("item_no") or str(index))
    _set(root, ".//Vehicle_document_type", vehicle.get("type"))
    _set(root, ".//Vehicle_document_brand", vehicle.get("brand"))
    _set(root, ".//Vehicle_document_model", vehicle.get("model"))
    _set(root, ".//Vehicle_document_year", vehicle.get("year"))
    _set(root, ".//Vehicle_document_condition", vehicle.get("condition"))
    _set(root, ".//Vehicle_document_steering", vehicle.get("steering"))
    _set(root, ".//Vehicle_document_engine_power", vehicle.get("engine_power"))
    _set(
        root,
        ".//Vehicle_document_engine_power_unit",
        vehicle.get("engine_power_unit"),
    )
    _set(root, ".//Vehicle_document_chasis", vehicle.get("chassis"))
    _set(root, ".//Vehicle_document_engine", vehicle.get("engine"))
    _set(root, ".//Vehicle_document_color", vehicle.get("color"))
    _set(root, ".//Vehicle_document_fuel_type", vehicle.get("fuel_type"))
    _set(root, ".//Vehicle_document_max_speed", vehicle.get("max_speed"))
    _set(
        root,
        ".//Vehicle_document_addional_information",
        vehicle.get("additional_information"),
    )


def build_asycuda_xml(data: dict, doc_type: str = "INVOICE") -> str:
    """Build an ASYCUDA World SAD XML document from extracted data.

    The header sections follow the ASYCUDA export template exactly. Items and
    containers are emitted only for records found in the uploaded document.
    """
    data = data or {}
    items = [item for item in (data.get("items") or []) if isinstance(item, dict)]
    containers = [
        container
        for container in (data.get("containers") or [])
        if isinstance(container, dict)
    ]
    vehicles = [
        vehicle
        for vehicle in (data.get("vehicles") or [])
        if isinstance(vehicle, dict)
    ]

    header = copy.deepcopy(TEMPLATES["asycuda_header.xml"])
    root = header.getroot()
    _fill_header(root, data, doc_type, items)

    for index, container in enumerate(containers, start=1):
        item = items[index - 1] if index <= len(items) else (items[0] if items else {})
        node = copy.deepcopy(TEMPLATES["asycuda_container.xml"]).getroot()
        _fill_container(node, container, item)
        root.append(node)

    for index, item in enumerate(items, start=1):
        node = copy.deepcopy(TEMPLATES["asycuda_item.xml"]).getroot()
        _fill_item(node, item, data)
        root.append(node)

    for index, vehicle in enumerate(vehicles, start=1):
        node = copy.deepcopy(TEMPLATES["asycuda_vehicle.xml"]).getroot()
        _fill_vehicle(node, vehicle, index)
        root.append(node)

    ET.indent(root, space="")
    body = ET.tostring(root, encoding="unicode")
    body = re.sub(r"<(/?)([A-Za-z_][\w.:-]*)\s*/>", r"<\1\2/>", body)
    return '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n' + body
