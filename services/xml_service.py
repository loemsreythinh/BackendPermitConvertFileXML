import xml.etree.ElementTree as ET
import time
import random

def create_element_with_text(parent, tag: str, text: str = None):
    elem = ET.SubElement(parent, tag)
    if text is not None and text != "":
        elem.text = str(text)
    return elem

def create_null_element(parent, tag: str):
    elem = ET.SubElement(parent, tag)
    ET.SubElement(elem, "null")
    return elem

def build_asycuda_xml(data: dict) -> str:
    """
    បម្លែង JSON Data ដែល AI parse បានឱ្យទៅជា ASYCUDA XML ស្តង់ដារគយ
    """
    root_id = str(random.randint(100000000, 999999999))
    root = ET.Element("ASYCUDA", id=root_id)

    # 1. Export Release
    exp_rel = ET.SubElement(root, "Export_release")
    ET.SubElement(exp_rel, "Date_of_exit")
    ET.SubElement(exp_rel, "Time_of_exit")
    create_null_element(exp_rel, "Actual_office_of_exit_code")
    create_null_element(exp_rel, "Actual_office_of_exit_name")
    create_null_element(exp_rel, "Exit_reference")
    create_null_element(exp_rel, "Comments")

    # 2. Assessment notice & Global taxes
    ET.SubElement(root, "Assessment_notice")
    ET.SubElement(root, "Global_taxes")

    items_list = data.get("items", [])
    total_pkgs = data.get("total_cartons", str(len(items_list)))

    # 3. Property
    prop = ET.SubElement(root, "Property")
    create_element_with_text(prop, "Sad_flow", "I")
    forms = ET.SubElement(prop, "Forms")
    create_element_with_text(forms, "Number_of_the_form", "1")
    create_element_with_text(forms, "Total_number_of_forms", "1")
    nbers = ET.SubElement(prop, "Nbers")
    ET.SubElement(nbers, "Number_of_loading_lists")
    create_element_with_text(nbers, "Total_number_of_items", str(len(items_list)))
    create_element_with_text(nbers, "Total_number_of_packages", str(total_pkgs))
    create_null_element(prop, "Place_of_declaration")
    ET.SubElement(prop, "Date_of_declaration")
    create_element_with_text(prop, "Selected_page", "1")

    # 4. Identification
    ident = ET.SubElement(root, "Identification")
    off = ET.SubElement(ident, "Office_segment")
    create_element_with_text(off, "Customs_clearance_office_code", data.get("office_code", "SHV11"))
    create_element_with_text(off, "Customs_Clearance_office_name", data.get("office_name", "Sihanouk Ville Port CEB"))
    
    dec_type = ET.SubElement(ident, "Type")
    create_element_with_text(dec_type, "Type_of_declaration", "IM")
    create_element_with_text(dec_type, "Declaration_gen_procedure_code", "4")
    create_null_element(dec_type, "Type_of_transit_document")

    create_element_with_text(ident, "Manifest_reference_number", data.get("manifest_number", ""))
    reg = ET.SubElement(ident, "Registration")
    create_element_with_text(reg, "Serial_number", "I")
    create_element_with_text(reg, "Number", "preview")
    create_element_with_text(reg, "Date", data.get("date", ""))

    # 5. Traders
    traders = ET.SubElement(root, "Traders")
    exp = ET.SubElement(traders, "Exporter")
    create_null_element(exp, "Exporter_code")
    create_element_with_text(exp, "Exporter_name", data.get("exporter", ""))

    cng = ET.SubElement(traders, "Consignee")
    create_element_with_text(cng, "Consignee_code", data.get("consignee_code", ""))
    create_element_with_text(cng, "Consignee_name", data.get("importer", ""))

    # 6. General Information
    gen_info = ET.SubElement(root, "General_information")
    cntry = ET.SubElement(gen_info, "Country")
    create_element_with_text(cntry, "Country_first_destination", "SG")
    create_null_element(cntry, "Trading_country")
    exp_c = ET.SubElement(cntry, "Export")
    create_element_with_text(exp_c, "Export_country_code", data.get("country_origin", "CN"))
    dest_c = ET.SubElement(cntry, "Destination")
    create_element_with_text(dest_c, "Destination_country_code", "KH")
    create_element_with_text(dest_c, "Destination_country_name", "Cambodia")

    # 7. Transport
    trans = ET.SubElement(root, "Transport")
    means = ET.SubElement(trans, "Means_of_transport")
    border_info = ET.SubElement(means, "Border_information")
    create_element_with_text(border_info, "Mode", "1")
    create_element_with_text(means, "Inland_mode_of_transport", "3")
    create_element_with_text(trans, "Container_flag", "true" if data.get("containers") else "false")

    deliv = ET.SubElement(trans, "Delivery_terms")
    create_element_with_text(deliv, "Code", data.get("incoterms", "CIF"))
    create_element_with_text(deliv, "Place", data.get("delivery_place", "SIHANOUKVILLE"))

    # 8. Valuation (General)
    val = ET.SubElement(root, "Valuation")
    create_element_with_text(val, "Calculation_working_mode", "0")
    create_element_with_text(val, "Total_cost", "0")
    create_element_with_text(val, "Total_CIF", data.get("total_cif", "0"))
    gs_inv = ET.SubElement(val, "Gs_Invoice")
    create_element_with_text(gs_inv, "Amount_foreign_currency", data.get("total_amount", "0"))
    create_element_with_text(gs_inv, "Currency_code", data.get("currency", "USD"))
    create_element_with_text(gs_inv, "Currency_rate", "4046")

    # 9. Loop Items
    for idx, item in enumerate(items_list, 1):
        item_el = ET.SubElement(root, "Item")
        
        # Attached documents (Commercial Invoice / COO)
        att_doc = ET.SubElement(item_el, "Attached_documents")
        create_element_with_text(att_doc, "Attached_document_code", "IV01")
        create_element_with_text(att_doc, "Attached_document_name", "Commercial Invoice")
        create_element_with_text(att_doc, "Attached_document_reference", data.get("doc_number", ""))
        create_element_with_text(att_doc, "Attached_document_date", data.get("date", ""))

        # Packages
        pkgs = ET.SubElement(item_el, "Packages")
        create_element_with_text(pkgs, "Number_of_packages", str(item.get("cartons", "1")))
        create_element_with_text(pkgs, "Kind_of_packages_code", "PK")
        create_element_with_text(pkgs, "Kind_of_packages_name", "Packages")

        # Tarification / HS Code
        tarif = ET.SubElement(item_el, "Tarification")
        create_null_element(tarif, "Tarification_data")
        hscode = ET.SubElement(tarif, "HScode")
        create_element_with_text(hscode, "Commodity_code", item.get("hs_code", "87116093"))
        create_element_with_text(hscode, "Precision_1", "00")
        create_element_with_text(tarif, "Extended_customs_procedure", "4000")
        create_element_with_text(tarif, "National_customs_procedure", "000")
        create_element_with_text(tarif, "Item_price", str(item.get("total_price", "0")))
        create_element_with_text(tarif, "Valuation_method_code", "9")

        # Goods Description
        goods_desc = ET.SubElement(item_el, "Goods_description")
        create_element_with_text(goods_desc, "Country_of_origin_code", data.get("country_origin", "CN"))
        create_element_with_text(goods_desc, "Description_of_goods", item.get("description", ""))
        create_element_with_text(goods_desc, "Commercial_Description", item.get("description", ""))

        # Item Valuation (Weights & Price)
        val_item = ET.SubElement(item_el, "Valuation_item")
        wt = ET.SubElement(val_item, "Weight_itm")
        create_element_with_text(wt, "Gross_weight_itm", str(item.get("gross_weight", "0")))
        create_element_with_text(wt, "Net_weight_itm", str(item.get("net_weight", "0")))
        
        itm_inv = ET.SubElement(val_item, "Item_Invoice")
        create_element_with_text(itm_inv, "Amount_foreign_currency", str(item.get("total_price", "0")))
        create_element_with_text(itm_inv, "Currency_code", data.get("currency", "USD"))
        create_element_with_text(itm_inv, "Currency_rate", "4046")

    # Format Output XML
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")