"""Unit tests for FLK business validation rules."""

from pathlib import Path

from egisso_to_ecp.domain.flk_rules import validate_and_convert_record
from egisso_to_ecp.domain.models import ConversionConfig, OldEgissoRecord, ValidationSeverity
from egisso_to_ecp.domain.normalizers import is_uuid_str


def make_valid_record() -> OldEgissoRecord:
    return OldEgissoRecord(
        file_source="test.xlsx",
        row_index=2,
        fact_id="FACT-001",
        lmsz_id="0377",
        category_id="101",
        onmsz_code="0377",
        snils_recip="112-233-445 95",
        family_name_recip="Иванов",
        name_recip="Иван",
        patronymic_recip="Иванович",
        gender_recip="1",
        birth_date_recip="2000-01-15",
        decision_date="2024-05-01",
        date_start="2024-05-01",
        date_finish="2024-05-31",
        amount=5000.0,
        measury_code="01",
        oktmo="62701000001",
    )


class TestFlkRules:
    def test_valid_record_conversion(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = make_valid_record()
        decision, issues = validate_and_convert_record(rec, cfg)

        assert decision is not None
        assert decision.snils_recipient == "11223344595"
        assert decision.family_name == "Иванов"
        assert decision.first_name == "Иван"
        assert decision.patronymic == "Иванович"
        assert decision.birth_date == "2000-01-15"
        assert decision.oktmo == "62701000001"
        assert decision.is_historical is True
        assert len(decision.periods) == 1
        assert decision.periods[0].amount == "5000.00"
        assert decision.periods[0].measury_code == "383"
        assert is_uuid_str(decision.id_decision)
        assert is_uuid_str(decision.id_measure)
        assert decision.id_decision != decision.id_measure
        assert decision.id_onmsz == "0377"
        assert decision.reason_num == "FACT-001"

    def test_non_guid_fact_id_is_not_used_as_record_id(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        decision, _ = validate_and_convert_record(make_valid_record(), cfg)
        assert decision is not None
        assert decision.id_decision != "FACT-001"
        assert is_uuid_str(decision.id_decision)

    def test_guid_fact_uuid_preserved_in_measure_id_and_record_id_regenerated(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = make_valid_record()
        rec.assignment_fact_uuid = "1a2b3c4d-0001-4a5b-8c6d-000000000001"
        dec1, _ = validate_and_convert_record(rec, cfg)
        dec2, _ = validate_and_convert_record(rec, cfg)
        assert dec1 is not None and dec2 is not None
        assert dec1.id_measure == "1a2b3c4d-0001-4a5b-8c6d-000000000001"
        assert dec2.id_measure == "1a2b3c4d-0001-4a5b-8c6d-000000000001"
        assert is_uuid_str(dec1.id_decision)
        assert is_uuid_str(dec2.id_decision)
        assert dec1.id_decision != "1a2b3c4d-0001-4a5b-8c6d-000000000001"
        assert dec1.id_decision != dec2.id_decision

    def test_guid_onmsz_fallback_is_rejected(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = make_valid_record()
        rec.onmsz_code = "88e2558c-7d6a-42e5-94c8-af9e8444d6c1"
        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is None
        assert any(i.field_name == "ONMSZCode" for i in issues)

    def test_uuid_measure_and_generated_decision_num(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = OldEgissoRecord(
            file_source="sample.xlsx",
            row_index=4,
            lmsz_id="88e2558c-7d6a-42e5-94c8-af9e8444d6c1",
            category_id="d534a0cc-c323-4845-b18f-00ea013493bb",
            onmsz_code="6220.000001",
            snils_recip="11223344595",
            family_name_recip="Иванов",
            name_recip="Иван",
            birth_date_recip="2000-01-15",
            decision_date="2026-11-11",
            date_start="2026-11-06",
            amount=940.13,
        )
        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is not None
        assert decision.id_onmsz == "6220000001"
        assert decision.code_msz == "220119"  # Default federal TMSZ
        assert decision.reason_num == "РЕШ-20261111-0004"
        assert is_uuid_str(decision.id_measure)
        assert is_uuid_str(decision.id_decision)
        assert decision.id_measure != decision.id_decision
        assert decision.code_lmsz == "88e2558c-7d6a-42e5-94c8-af9e8444d6c1"
        assert decision.local_category_code == "d534a0cc-c323-4845-b18f-00ea013493bb"
        assert not [i for i in issues if i.severity.value == "ERROR"]

        # Test fallback when code_tmsz is cleared
        cfg_custom = ConversionConfig(input_path=Path("."), output_dir=Path("."), code_tmsz="")
        dec_custom, _ = validate_and_convert_record(rec, cfg_custom)
        assert dec_custom is not None
        assert dec_custom.code_msz == "6220000001"

    def test_inn_kpp_ogrn_organization_requisites(self) -> None:
        cfg = ConversionConfig(
            input_path=Path("."),
            output_dir=Path("."),
            onmsz_inn="3307010131",
            onmsz_kpp="333401001",
            onmsz_ogrn="1023302154226",
            code_tmsz="220119",
            code_lmsz_num="3200133300153",
            code_category_num="3200133300153115004",
            funding_source="5",
        )
        rec = make_valid_record()
        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is not None
        assert decision.inn == "3307010131"
        assert decision.kpp == "333401001"
        assert decision.ogrn == "1023302154226"
        assert decision.code_msz == "220119"
        assert decision.lmsz_code_num == "3200133300153"
        assert decision.category_code_num == "3200133300153115004"
        assert decision.funding_source == "5"

    def test_invalid_snils_blocks_decision(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = make_valid_record()
        rec.snils_recip = "000-000-000 00"  # Invalid identical digits

        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is None
        assert any(i.field_name == "СНИЛС_recip" and i.severity == ValidationSeverity.ERROR for i in issues)

    def test_birth_date_after_decision_blocks(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = make_valid_record()
        rec.birth_date_recip = "2025-01-01"
        rec.decision_date = "2024-01-01"

        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is None
        assert any("рождения не может быть позже" in i.message for i in issues)

    def test_start_date_after_finish_blocks(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = make_valid_record()
        rec.date_start = "2024-06-01"
        rec.date_finish = "2024-05-01"

        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is None
        assert any("начала назначения не может быть позже даты окончания" in i.message for i in issues)

    def test_empty_recipient_name_blocks(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = make_valid_record()
        rec.family_name_recip = ""

        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is None
        assert any(i.field_name == "FamilyName_recip" for i in issues)

    def test_numeric_excel_cells_coerced(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = OldEgissoRecord(
            file_source="sample.xlsx",
            row_index=5,
            lmsz_id=377,  # type: ignore[arg-type]
            category_id=101,  # type: ignore[arg-type]
            onmsz_code=377,  # type: ignore[arg-type]
            snils_recip=11223344595,  # type: ignore[arg-type]
            family_name_recip="Иванов",
            name_recip="Иван",
            gender_recip=1,  # type: ignore[arg-type]
            birth_date_recip="2000-01-15",
            decision_date="2024-05-01",
            date_start="2024-05-01",
            amount=3500,
            oktmo=61701000001,  # type: ignore[arg-type]
        )
        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is not None
        assert decision.snils_recipient == "11223344595"
        assert decision.oktmo == "61701000001"
        assert decision.region_code == "62"
        assert not [i for i in issues if i.severity == ValidationSeverity.ERROR]

    def test_path_year_month_hint_fallback(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = make_valid_record()
        rec.decision_date = None
        rec.date_start = None
        rec.date_finish = None
        rec.year_hint = 2024
        rec.month_hint = 7

        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is not None
        assert decision.decision_date == "2024-07-01"
        assert decision.date_start == "2024-07-01"
        assert any(i.severity == ValidationSeverity.WARNING and i.field_name == "decision_date" for i in issues)

    def test_related_person_valid_and_invalid(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = make_valid_record()
        rec.snils_reason = "112-233-445 95"
        rec.family_name_reason = "Петрова"
        rec.name_reason = "Анна"
        rec.birth_date_reason = "1980-03-10"

        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is not None
        assert len(decision.related_persons) == 1
        assert decision.related_persons[0].snils == "11223344595"

        rec_bad = make_valid_record()
        rec_bad.snils_reason = "12345"
        rec_bad.family_name_reason = ""
        decision_bad, bad_issues = validate_and_convert_record(rec_bad, cfg)
        assert decision_bad is None
        assert any(i.field_name == "SNILS_reason" and i.severity == ValidationSeverity.ERROR for i in bad_issues)

    def test_future_decision_date_warning_flk29(self) -> None:
        cfg = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec = make_valid_record()
        rec.decision_date = "2099-01-01"
        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is not None
        assert any("ФЛК №29" in i.message and i.severity == ValidationSeverity.WARNING for i in issues)

    def test_oktmo_default_fallback_and_override(self) -> None:
        # 1. Missing OKTMO in both record and config -> empty string (no hardcoded 62701000001) + warning
        cfg_empty = ConversionConfig(input_path=Path("."), output_dir=Path("."))
        rec_missing = make_valid_record()
        rec_missing.oktmo = None
        dec_empty, issues_empty = validate_and_convert_record(rec_missing, cfg_empty)
        assert dec_empty is not None
        assert dec_empty.oktmo == ""
        assert any(i.field_name == "OKTMO" and i.severity == ValidationSeverity.WARNING for i in issues_empty)

        # 2. Missing OKTMO in record, user configured default_oktmo -> uses user's OKTMO & SSRF region code
        cfg_default = ConversionConfig(
            input_path=Path("."),
            output_dir=Path("."),
            default_oktmo="11000000000",  # Архангельская область (ОКТМО 11... -> ССРФ 29)
            override_oktmo=False,
        )
        dec_def, issues_def = validate_and_convert_record(rec_missing, cfg_default)
        assert dec_def is not None
        assert dec_def.oktmo == "11000000000"
        assert dec_def.region_code == "29"
        assert not any(i.field_name == "OKTMO" for i in issues_def)

        # 3. Record has OKTMO, override_oktmo=False -> preserves record's OKTMO and maps SSRF
        rec_existing = make_valid_record()
        rec_existing.oktmo = "97701000001"  # Чувашская Республика (ОКТМО 97... -> ССРФ 21)
        dec_keep, _ = validate_and_convert_record(rec_existing, cfg_default)
        assert dec_keep is not None
        assert dec_keep.oktmo == "97701000001"
        assert dec_keep.region_code == "21"

        # 4. Record has old OKTMO, override_oktmo=True -> replaces with configured OKTMO (Москва 45... -> ССРФ 77)
        cfg_override = ConversionConfig(
            input_path=Path("."),
            output_dir=Path("."),
            default_oktmo="45382000",
            override_oktmo=True,
        )
        dec_over, issues_over = validate_and_convert_record(rec_existing, cfg_override)
        assert dec_over is not None
        assert dec_over.oktmo == "45382000"
        assert dec_over.region_code == "77"
        assert not any(i.field_name == "OKTMO" for i in issues_over)

        # 5. Explicit default_region_code overrides auto-detection
        cfg_explicit_reg = ConversionConfig(
            input_path=Path("."),
            output_dir=Path("."),
            default_oktmo="11800000000",
            override_oktmo=True,
            default_region_code="29",
        )
        dec_exp, _ = validate_and_convert_record(rec_existing, cfg_explicit_reg)
        assert dec_exp is not None
        assert dec_exp.region_code == "29"

    def test_onmsz_xs_choice_inn_kpp_ogrn_overrides_excel_onmsz_code(self) -> None:
        """When user sets INN/KPP/OGRN (without explicit onmsz_id), old Excel ONMSZCode must not be emitted."""
        from egisso_to_ecp.domain.models import EcpPackage
        from egisso_to_ecp.infrastructure.writers.ecp_schema import COL_INDEX, build_package_rows

        cfg = ConversionConfig(
            input_path=Path("."),
            output_dir=Path("."),
            onmsz_inn="3608003177",
            onmsz_kpp="360801001",
            onmsz_ogrn="1023600796317",
        )
        rec = make_valid_record()
        rec.onmsz_code = "61000000"

        decision, issues = validate_and_convert_record(rec, cfg)
        assert decision is not None
        assert not [i for i in issues if i.severity == ValidationSeverity.ERROR]
        assert decision.id_onmsz == ""
        assert decision.inn == "3608003177"
        assert decision.kpp == "360801001"
        assert decision.ogrn == "1023600796317"

        pkg = EcpPackage(
            package_id="18f52194-fc85-403f-8e83-0408fb1c33eb",
            provider_code="5450",
            creation_date="2026-12-23",
            year_month="2024-05",
            decisions=[decision],
        )
        rows = build_package_rows(pkg)
        dec_row = rows[2]
        assert dec_row[COL_INDEX["Решение_ОНМСЗ_ИдентификаторОНМСЗ"]] == ""
        assert dec_row[COL_INDEX["Решение_ОНМСЗ_РеквизитыОНМСЗ_ИНН"]] == "3608003177"
        assert dec_row[COL_INDEX["Решение_ОНМСЗ_РеквизитыОНМСЗ_КПП"]] == "360801001"
        assert dec_row[COL_INDEX["Решение_ОНМСЗ_РеквизитыОНМСЗ_ОГРН"]] == "1023600796317"

    def test_onmsz_xs_choice_explicit_id_suppresses_requisites(self) -> None:
        """When user explicitly sets onmsz_id, INN/KPP/OGRN must not be emitted alongside it."""
        from egisso_to_ecp.domain.models import EcpPackage
        from egisso_to_ecp.infrastructure.writers.ecp_schema import COL_INDEX, build_package_rows

        cfg = ConversionConfig(
            input_path=Path("."),
            output_dir=Path("."),
            onmsz_id="524",
            onmsz_inn="3608003177",
            onmsz_kpp="360801001",
            onmsz_ogrn="1023600796317",
        )
        rec = make_valid_record()
        rec.onmsz_code = "61000000"

        decision, _ = validate_and_convert_record(rec, cfg)
        assert decision is not None
        assert decision.id_onmsz == "524"
        assert decision.inn is None
        assert decision.kpp is None
        assert decision.ogrn is None

        pkg = EcpPackage(
            package_id="18f52194-fc85-403f-8e83-0408fb1c33eb",
            provider_code="39344",
            creation_date="2026-12-23",
            year_month="2024-05",
            decisions=[decision],
        )
        rows = build_package_rows(pkg)
        dec_row = rows[2]
        assert dec_row[COL_INDEX["Решение_ОНМСЗ_ИдентификаторОНМСЗ"]] == "524"
        assert dec_row[COL_INDEX["Решение_ОНМСЗ_РеквизитыОНМСЗ_ИНН"]] == ""
        assert dec_row[COL_INDEX["Решение_ОНМСЗ_РеквизитыОНМСЗ_КПП"]] == ""
        assert dec_row[COL_INDEX["Решение_ОНМСЗ_РеквизитыОНМСЗ_ОГРН"]] == ""

    def test_is_historical_toggle_for_current_and_historical_records(self) -> None:
        """is_historical=False leaves ПризнакИсторическихДанных empty in CSV; True sets 'true'."""
        from egisso_to_ecp.domain.models import EcpPackage
        from egisso_to_ecp.infrastructure.writers.ecp_schema import COL_INDEX, build_package_rows

        rec = make_valid_record()

        cfg_cur = ConversionConfig(input_path=Path("."), output_dir=Path("."), is_historical=False)
        dec_cur, _ = validate_and_convert_record(rec, cfg_cur)
        assert dec_cur is not None
        assert dec_cur.is_historical is False
        pkg_cur = EcpPackage(
            package_id="18f52194-fc85-403f-8e83-0408fb1c33eb",
            provider_code="39344",
            creation_date="2026-12-29",
            year_month="2027-01",
            decisions=[dec_cur],
        )
        rows_cur = build_package_rows(pkg_cur)
        assert rows_cur[2][COL_INDEX["Решение_СведенияОНазначении_ПризнакИсторическихДанных"]] == ""

        cfg_hist = ConversionConfig(input_path=Path("."), output_dir=Path("."), is_historical=True)
        dec_hist, _ = validate_and_convert_record(rec, cfg_hist)
        assert dec_hist is not None
        assert dec_hist.is_historical is True
        pkg_hist = EcpPackage(
            package_id="18f52194-fc85-403f-8e83-0408fb1c33eb",
            provider_code="39344",
            creation_date="2026-12-29",
            year_month="2024-05",
            decisions=[dec_hist],
        )
        rows_hist = build_package_rows(pkg_hist)
        assert rows_hist[2][COL_INDEX["Решение_СведенияОНазначении_ПризнакИсторическихДанных"]] == "true"

