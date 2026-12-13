"""Official SFR 5-regional-measures Excel template writer (REG_MEASURE_IMPORT_TEMPLATE_01)."""

from __future__ import annotations

import logging
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

import openpyxl

from egisso_to_ecp.domain.models import EcpDecision

logger = logging.getLogger(__name__)

TEMPLATE_FILENAME = "SHablonzagruzki_5mer_tek-4-12.xlsx"

FIVE_REGIONAL_MEASURES: frozenset[str] = frozenset(
    {
        "220102",  # Пособие для компенсации затрат на ребенка, получающего образование
        "220001",  # Субсидия на оплату жилого помещения и коммунальных услуг
        "220131",  # Обеспечение проезда на общественном транспорте, в том числе пригородного сообщения
        "120088",  # Предоставление бесплатного питания учащимся начальных классов
        "220154",  # Предоставление бесплатного питания учащимся или выплата его стоимости
        "320013",  # Предоставление бесплатного питания учащимся или выплата его стоимости
    }
)

_MEASURE_PREFIX: dict[str, str] = {
    "220102": "ШКЛ",
    "220001": "ЖКУ",
    "220131": "ПРЗ",
    "120088": "ПТН",
    "220154": "ПИТ",
    "320013": "ПИТ",
}

_ALLOWED_FORMS_BY_MEASURE: dict[str, tuple[str, ...]] = {
    "220131": ("2", "3"),
    "120088": ("1", "2"),
    "220154": ("1", "2"),
    "320013": ("1", "2"),
}


def resolve_five_measures_template(custom_path: Path | None = None) -> Path:
    """Resolves the bundled official SFR 5-measures Excel template path."""
    if custom_path is not None:
        return custom_path

    meipass = getattr(sys, "_MEIPASS", None)
    if isinstance(meipass, str):
        frozen_path = Path(meipass) / "templates" / TEMPLATE_FILENAME
        if frozen_path.exists():
            return frozen_path

    return Path(__file__).resolve().parent / "templates" / TEMPLATE_FILENAME


def _digits_11(snils: str) -> str:
    """Extracts digits from SNILS and zero-pads to strictly 11 characters."""
    digits = "".join(ch for ch in snils if ch.isdigit())
    return digits.zfill(11) if digits else ""


def _format_amount_2dp(raw_amount: str) -> str:
    """Formats numeric amount as '0.00' with dot decimal separator."""
    cleaned = raw_amount.strip().replace(",", ".")
    if not cleaned:
        return ""
    try:
        return f"{Decimal(cleaned):.2f}"
    except InvalidOperation:
        return cleaned


def _resolve_form_code(code_msz: str, raw_form: str) -> str:
    """Selects a valid provision form code for the target regional measure."""
    allowed = _ALLOWED_FORMS_BY_MEASURE.get(code_msz)
    if allowed is not None:
        if raw_form in allowed:
            return raw_form
        return allowed[0]
    if raw_form in ("1", "2", "3"):
        return raw_form
    return "1"


class FiveMeasuresXlsxWriter:
    """Writes decisions for the 5 regional measures into the official SFR Excel template."""

    def __init__(self, output_dir: Path, template_path: Path | None = None) -> None:
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.template_path = resolve_five_measures_template(template_path)

    def write_grouped(self, decisions: list[EcpDecision]) -> list[Path]:
        """
        Groups decisions by (code_msz, region_code) and writes one Excel workbook per group,
        complying with Rule 1 of REG_MEASURE_IMPORT_TEMPLATE_01 (one measure and one region per file).
        """
        if not decisions:
            return []

        if not self.template_path.exists():
            raise FileNotFoundError(
                f"Не найден официальный шаблон 5 мер СФР: {self.template_path}"
            )

        groups: dict[tuple[str, str], list[EcpDecision]] = defaultdict(list)
        for dec in decisions:
            code_msz = (dec.code_msz or "").strip()
            region = (dec.region_code or "").strip().zfill(2) if dec.region_code else "00"
            groups[(code_msz, region)].append(dec)

        written_paths: list[Path] = []
        for (code_msz, region), group_decisions in sorted(groups.items()):
            out_path = self.write_single_group(code_msz, region, group_decisions)
            written_paths.append(out_path)
        return written_paths

    def write_single_group(
        self,
        code_msz: str,
        region_code: str,
        decisions: list[EcpDecision],
    ) -> Path:
        """Writes a single measure + region batch into a copy of the official SFR template."""
        wb = openpyxl.load_workbook(self.template_path)
        ws_res = wb["Решения"]
        ws_per = wb["Периоды"]

        ws_res["B1"] = region_code

        if ws_res.max_row >= 5:
            ws_res.delete_rows(5, ws_res.max_row - 4)
        if ws_per.max_row >= 5:
            ws_per.delete_rows(5, ws_per.max_row - 4)

        prefix = _MEASURE_PREFIX.get(code_msz, "МСЗ")
        per_row_idx = 5

        for idx, dec in enumerate(decisions, start=1):
            ext_num = f"{prefix}-{region_code}-{idx:06d}"
            basis_code = "1" if dec.decision_basis in ("1", "") else "2"
            snils_11 = _digits_11(dec.snils_recipient)
            child_snils = ""
            if code_msz == "220102" and dec.related_persons:
                child_snils = _digits_11(dec.related_persons[0].snils)
            cat_code = dec.local_category_code or dec.category_code_num or dec.id_category
            form_code = _resolve_form_code(code_msz, dec.assignment_form)

            r_row = 4 + idx
            ws_res.cell(row=r_row, column=1, value=ext_num)
            ws_res.cell(row=r_row, column=2, value=dec.decision_date)
            ws_res.cell(row=r_row, column=3, value=basis_code)

            c_snils = ws_res.cell(row=r_row, column=4, value=snils_11)
            c_snils.number_format = "@"

            c_child = ws_res.cell(row=r_row, column=5, value=child_snils)
            c_child.number_format = "@"

            c_cat = ws_res.cell(row=r_row, column=6, value=str(cat_code))
            c_cat.number_format = "@"

            ws_res.cell(row=r_row, column=7, value=form_code)

            for per in dec.periods:
                ws_per.cell(row=per_row_idx, column=1, value=ext_num)
                ws_per.cell(row=per_row_idx, column=2, value=per.date_start)
                ws_per.cell(row=per_row_idx, column=3, value=per.date_finish or "")
                c_amt = ws_per.cell(
                    row=per_row_idx,
                    column=4,
                    value=_format_amount_2dp(per.amount),
                )
                c_amt.number_format = "@"
                per_row_idx += 1

        filename = f"Шаблон_5мер_{code_msz}_рег{region_code}.xlsx"
        out_path = self.output_dir / filename
        wb.save(out_path)
        wb.close()

        logger.info(
            "Шаблон 5 мер (XLSX) записан: %s (записей: %d)",
            out_path.name,
            len(decisions),
        )
        return out_path
