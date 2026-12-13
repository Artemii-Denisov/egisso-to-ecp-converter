"""Unit tests for the official SFR 5-regional-measures Excel template writer."""

from __future__ import annotations

from pathlib import Path

import openpyxl

from egisso_to_ecp.domain.models import EcpDecision, EcpPeriod, RelatedPerson
from egisso_to_ecp.infrastructure.writers.ecp_five_measures_writer import (
    FIVE_REGIONAL_MEASURES,
    FiveMeasuresXlsxWriter,
)


def _make_decision(
    *,
    code_msz: str,
    region_code: str = "10",
    snils: str = "012-345-678 90",
    amount: str = "1500.5",
    assignment_form: str = "1",
    child_snils: str | None = None,
) -> EcpDecision:
    related = (
        [
            RelatedPerson(
                snils=child_snils,
                family_name="Иванов",
                first_name="Петр",
                birth_date="2015-05-01",
            )
        ]
        if child_snils
        else []
    )
    return EcpDecision(
        id_decision="11111111-1111-1111-1111-111111111111",
        snils_recipient=snils,
        family_name="Иванова",
        first_name="Анна",
        gender="Ж",
        birth_date="1990-01-01",
        decision_date="2025-09-01",
        date_start="2025-09-01",
        id_onmsz="524",
        code_msz=code_msz,
        lmsz_code_num=f"{code_msz}1000001",
        id_category="cat-1",
        category_code_num="4",
        local_category_code="2201541000133000001",
        region_code=region_code,
        oktmo="86701000001",
        assignment_form=assignment_form,
        periods=[
            EcpPeriod(
                id_period="1",
                amount=amount,
                measury_code="383",
                date_start="2025-09-01",
                date_finish="2025-12-31",
            )
        ],
        related_persons=related,
    )


def test_five_measures_set_contains_all_six_sfr_tmsz_codes() -> None:
    assert {"220102", "220001", "220131", "120088", "220154", "320013"} == FIVE_REGIONAL_MEASURES


def test_five_measures_writer_groups_by_measure_and_region(tmp_path: Path) -> None:
    writer = FiveMeasuresXlsxWriter(tmp_path)
    decisions = [
        _make_decision(code_msz="220154", region_code="10", snils="001-234-567 89", amount="940.1"),
        _make_decision(
            code_msz="220102",
            region_code="10",
            snils="123-456-789 01",
            amount="5000",
            child_snils="009-876-543 21",
        ),
        _make_decision(code_msz="220131", region_code="29", assignment_form="1", amount="500"),
    ]

    paths = writer.write_grouped(decisions)
    assert len(paths) == 3
    names = sorted(p.name for p in paths)
    assert names == [
        "Шаблон_5мер_220102_рег10.xlsx",
        "Шаблон_5мер_220131_рег29.xlsx",
        "Шаблон_5мер_220154_рег10.xlsx",
    ]

    # Verify nutrition workbook (220154, region 10)
    wb_pit = openpyxl.load_workbook(tmp_path / "Шаблон_5мер_220154_рег10.xlsx")
    assert wb_pit["Инструкция"]["B3"].value == "REG_MEASURE_IMPORT_TEMPLATE_01"
    ws_res = wb_pit["Решения"]
    ws_per = wb_pit["Периоды"]
    assert ws_res["B1"].value == "10"
    assert ws_res["A5"].value == "ПИТ-10-000001"
    assert ws_res["D5"].value == "00123456789"
    assert ws_res["F5"].value == "2201541000133000001"
    assert ws_res["G5"].value == "1"
    assert ws_per["A5"].value == "ПИТ-10-000001"
    assert ws_per["D5"].value == "940.10"
    wb_pit.close()

    # Verify school child SNILS populated for 220102
    wb_sch = openpyxl.load_workbook(tmp_path / "Шаблон_5мер_220102_рег10.xlsx")
    assert wb_sch["Решения"]["E5"].value == "00987654321"
    wb_sch.close()

    # Verify transport (220131) coerces invalid form '1' to allowed '2'
    wb_tr = openpyxl.load_workbook(tmp_path / "Шаблон_5мер_220131_рег29.xlsx")
    assert wb_tr["Решения"]["B1"].value == "29"
    assert wb_tr["Решения"]["G5"].value == "2"
    wb_tr.close()
