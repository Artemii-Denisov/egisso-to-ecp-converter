"""Format-Logical Control (FLK) rules according to GIS ECP specification."""

from __future__ import annotations

import re
import uuid
from datetime import date
from typing import TYPE_CHECKING

from egisso_to_ecp.domain.models import (
    EcpDecision,
    EcpPeriod,
    LmszMappingRule,
    OldEgissoRecord,
    RelatedPerson,
    ValidationIssue,
    ValidationSeverity,
)
from egisso_to_ecp.domain.normalizers import (
    is_uuid_str,
    normalize_amount,
    normalize_boolean_flag,
    normalize_code_num,
    normalize_date,
    normalize_form_code,
    normalize_gender,
    normalize_measury_code,
    normalize_oktmo,
    normalize_onmsz_id,
    normalize_snils,
    resolve_region_code,
)

if TYPE_CHECKING:
    from egisso_to_ecp.domain.models import ConversionConfig


def find_matching_rule(
    record: OldEgissoRecord, rules: list[LmszMappingRule]
) -> LmszMappingRule | None:
    """
    Finds the best matching mapping rule for an incoming record.
    Evaluation priority:
      1. Exact match on both LMSZ UUID and Category UUID.
      2. Match on LMSZ UUID and normalized Category Code.
      3. Match on normalized LMSZ Code and Category UUID.
      4. Match on normalized LMSZ Code and normalized Category Code.
      5. Match on LMSZ UUID alone.
      6. Match on normalized LMSZ Code alone.
      7. Match on LMSZ Name substring in record content/comment.
    """
    if not rules:
        return None

    rec_lmsz = (record.lmsz_id or "").strip()
    rec_cat = (record.category_id or "").strip()
    rec_lmsz_norm = normalize_code_num(rec_lmsz)
    rec_cat_norm = normalize_code_num(rec_cat)
    rec_content = (record.content or record.comment or "").strip().lower()

    # Priority 1: Both UUIDs match exactly
    if is_uuid_str(rec_lmsz) and is_uuid_str(rec_cat):
        for r in rules:
            if (
                r.lmsz_uuid.lower() == rec_lmsz.lower()
                and r.category_uuid.lower() == rec_cat.lower()
            ):
                return r

    # Priority 2: LMSZ UUID + Category code match
    if is_uuid_str(rec_lmsz) and rec_cat:
        for r in rules:
            if r.lmsz_uuid.lower() == rec_lmsz.lower():
                if normalize_code_num(r.category_code) == rec_cat_norm:
                    return r

    # Priority 3: LMSZ code + Category UUID match
    if rec_lmsz and is_uuid_str(rec_cat):
        for r in rules:
            if r.category_uuid.lower() == rec_cat.lower():
                if normalize_code_num(r.lmsz_code) == rec_lmsz_norm:
                    return r

    # Priority 4: Both codes match (LMSZ code & Category code)
    if rec_lmsz and rec_cat:
        for r in rules:
            if (
                normalize_code_num(r.lmsz_code) == rec_lmsz_norm
                and normalize_code_num(r.category_code) == rec_cat_norm
            ):
                return r

    # Priority 5: LMSZ UUID alone
    if is_uuid_str(rec_lmsz):
        for r in rules:
            if r.lmsz_uuid.lower() == rec_lmsz.lower():
                return r

    # Priority 6: LMSZ Code alone
    if rec_lmsz_norm:
        for r in rules:
            if normalize_code_num(r.lmsz_code) == rec_lmsz_norm:
                return r

    # Priority 7: Content / measure name substring or stem match
    if rec_content:
        words_rec = set(re.findall(r"\w{4,}", rec_content))
        stems_rec = {w[:5] for w in words_rec}
        for r in rules:
            if r.lmsz_name and len(r.lmsz_name) >= 4:
                name_clean = r.lmsz_name.strip().lower()
                if name_clean in rec_content or rec_content in name_clean:
                    return r
                words_rule = set(re.findall(r"\w{4,}", name_clean))
                stems_rule = {w[:5] for w in words_rule}
                common_stems = stems_rec & stems_rule
                if len(common_stems) >= 2 or (len(words_rule) == 1 and bool(common_stems)):
                    return r

    return None


def validate_and_convert_record(
    record: OldEgissoRecord,
    config: ConversionConfig,
) -> tuple[EcpDecision | None, list[ValidationIssue]]:
    """
    Validates an incoming EGISSO record against ECP FLK rules and converts it
    to an EcpDecision with associated EcpPeriod if valid.

    Returns:
        tuple[EcpDecision | None, list[ValidationIssue]]
    """
    issues: list[ValidationIssue] = []

    # 1. SNILS
    snils, snils_err = normalize_snils(record.snils_recip)
    if snils_err:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="СНИЛС_recip",
                value=str(record.snils_recip),
                message=snils_err,
                severity=ValidationSeverity.ERROR,
            )
        )

    # 2. Names
    f_name = (record.family_name_recip or "").strip()
    n_name = (record.name_recip or "").strip()
    p_name = (record.patronymic_recip or "").strip() or None

    if not f_name:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="FamilyName_recip",
                value=f_name,
                message="Фамилия получателя не может быть пустой",
                severity=ValidationSeverity.ERROR,
            )
        )
    if not n_name:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="Name_recip",
                value=n_name,
                message="Имя получателя не может быть пустым",
                severity=ValidationSeverity.ERROR,
            )
        )

    # 3. Birth Date
    birth_date, bdate_err = normalize_date(record.birth_date_recip)
    if bdate_err:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="BirthDate_recip",
                value=str(record.birth_date_recip),
                message=f"Ошибка даты рождения: {bdate_err}",
                severity=ValidationSeverity.ERROR,
            )
        )

    # 4. Gender
    gender = normalize_gender(record.gender_recip)

    # 5. Codes: Category and ONMSZ
    category_id = str(record.category_id).strip()
    if not category_id:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="categoryID",
                value=category_id,
                message="ИД категории получателя обязателен",
                severity=ValidationSeverity.ERROR,
            )
        )

    onmsz_code = str(record.onmsz_code or record.lmsz_id).strip()
    # Решение_ОНМСЗ_ИдентификаторОНМСЗ has type `long`: a GUID (e.g. LMSZID used as a
    # fallback) or an all-zero placeholder must never be squeezed into it.
    if is_uuid_str(onmsz_code) or not re.sub(r"[\D0]", "", onmsz_code):
        onmsz_code = ""

    has_onmsz_reqs = bool(
        config.onmsz_id.strip()
        or (config.onmsz_inn.strip() and config.onmsz_kpp.strip() and config.onmsz_ogrn.strip())
        or onmsz_code
    )
    if not has_onmsz_reqs:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="ONMSZCode",
                value=onmsz_code,
                message="Не указан код ОНМСЗ или реквизиты организации (ИНН/КПП/ОГРН)",
                severity=ValidationSeverity.ERROR,
            )
        )

    # 6. OKTMO
    raw_oktmo_empty = record.oktmo is None or str(record.oktmo).strip() == ""
    has_configured_oktmo = bool(config.default_oktmo.strip())
    if has_configured_oktmo and (config.override_oktmo or raw_oktmo_empty):
        oktmo, oktmo_warn = normalize_oktmo(config.default_oktmo, "")
        oktmo_issue_val = config.default_oktmo
    else:
        oktmo, oktmo_warn = normalize_oktmo(record.oktmo, config.default_oktmo)
        oktmo_issue_val = "" if record.oktmo is None else str(record.oktmo)

    if oktmo_warn:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="OKTMO",
                value=oktmo_issue_val,
                message=oktmo_warn,
                severity=ValidationSeverity.WARNING,
            )
        )

    # 7. Dates: decision_date, date_start, date_finish (with path year/month fallback)
    hint_date: str | None = None
    if record.year_hint and record.month_hint:
        hint_date = f"{record.year_hint:04d}-{record.month_hint:02d}-01"

    dec_date: str | None
    is_dec_empty = record.decision_date is None or str(record.decision_date).strip() == ""
    if is_dec_empty and hint_date:
        dec_date = hint_date
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="decision_date",
                value=dec_date,
                message=f"Дата решения не указана, восстановлена из пути/имени файла ({dec_date})",
                severity=ValidationSeverity.WARNING,
            )
        )
    else:
        dec_date, dec_err = normalize_date(record.decision_date)
        if dec_err:
            issues.append(
                ValidationIssue(
                    file_source=record.file_source,
                    row_index=record.row_index,
                    field_name="decision_date",
                    value=str(record.decision_date),
                    message=f"Ошибка даты решения: {dec_err}",
                    severity=ValidationSeverity.ERROR,
                )
            )

    start_date: str | None
    is_start_empty = record.date_start is None or str(record.date_start).strip() == ""
    if is_start_empty and hint_date:
        start_date = hint_date
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="dateStart",
                value=start_date,
                message=f"Дата начала не указана, восстановлена из пути/имени файла ({start_date})",
                severity=ValidationSeverity.WARNING,
            )
        )
    else:
        start_date, start_err = normalize_date(record.date_start)
        if start_err:
            issues.append(
                ValidationIssue(
                    file_source=record.file_source,
                    row_index=record.row_index,
                    field_name="dateStart",
                    value=str(record.date_start),
                    message=f"Ошибка даты начала: {start_err}",
                    severity=ValidationSeverity.ERROR,
                )
            )

    finish_date: str | None = None
    if record.date_finish:
        finish_date, finish_err = normalize_date(record.date_finish)
        if finish_err:
            issues.append(
                ValidationIssue(
                    file_source=record.file_source,
                    row_index=record.row_index,
                    field_name="dateFinish",
                    value=str(record.date_finish),
                    message=f"Ошибка даты окончания: {finish_err}",
                    severity=ValidationSeverity.WARNING,
                )
            )

    # Cross-date validation
    if start_date and finish_date and start_date > finish_date:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="dateStart_dateFinish",
                value=f"{start_date} > {finish_date}",
                message="Дата начала назначения не может быть позже даты окончания",
                severity=ValidationSeverity.ERROR,
            )
        )

    if birth_date and dec_date and birth_date > dec_date:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="BirthDate_decisionDate",
                value=f"{birth_date} > {dec_date}",
                message="Дата рождения не может быть позже даты принятия решения",
                severity=ValidationSeverity.ERROR,
            )
        )

    if dec_date and dec_date > date.today().strftime("%Y-%m-%d"):
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="decision_date",
                value=dec_date,
                message="Дата решения позже текущей даты (ФЛК №29)",
                severity=ValidationSeverity.WARNING,
            )
        )

    # 8. Amount, Equivalent Amount, Form, Monetization and Measury Code
    amount_str, amt_err = normalize_amount(record.amount)
    if amt_err:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="amount",
                value=str(record.amount),
                message=amt_err,
                severity=ValidationSeverity.WARNING,
            )
        )

    eq_amount_str: str | None = None
    if record.equivalent_amount is not None and str(record.equivalent_amount).strip() != "":
        eq_val, eq_err = normalize_amount(record.equivalent_amount)
        if eq_err:
            issues.append(
                ValidationIssue(
                    file_source=record.file_source,
                    row_index=record.row_index,
                    field_name="equivalentAmount",
                    value=str(record.equivalent_amount),
                    message=eq_err,
                    severity=ValidationSeverity.WARNING,
                )
            )
        else:
            eq_amount_str = eq_val

    measury = normalize_measury_code(record.measury_code, config.default_measury_code)
    assignment_form = normalize_form_code(record.form_code, default="1")
    monetization_flag = (
        normalize_boolean_flag(record.monetization)
        if record.monetization is not None and str(record.monetization).strip() != ""
        else None
    )

    # 9. Related person (СвязанноеЛицо / *_reason) validation
    related_persons: list[RelatedPerson] = []
    if record.snils_reason and record.snils_reason.strip():
        rel_snils, rel_snils_err = normalize_snils(record.snils_reason)
        if rel_snils_err:
            issues.append(
                ValidationIssue(
                    file_source=record.file_source,
                    row_index=record.row_index,
                    field_name="SNILS_reason",
                    value=record.snils_reason,
                    message=f"Ошибка СНИЛС связанного лица: {rel_snils_err}",
                    severity=ValidationSeverity.ERROR,
                )
            )
        rel_f = (record.family_name_reason or "").strip()
        rel_n = (record.name_reason or "").strip()
        rel_p = (record.patronymic_reason or "").strip() or None
        if not rel_f or not rel_n:
            issues.append(
                ValidationIssue(
                    file_source=record.file_source,
                    row_index=record.row_index,
                    field_name="FamilyName_reason",
                    value=f"{rel_f} {rel_n}".strip(),
                    message="Для связанного лица не заполнены фамилия или имя",
                    severity=ValidationSeverity.ERROR,
                )
            )
        rel_bdate, rel_bdate_err = normalize_date(record.birth_date_reason)
        if rel_bdate_err:
            issues.append(
                ValidationIssue(
                    file_source=record.file_source,
                    row_index=record.row_index,
                    field_name="BirthDate_reason",
                    value=str(record.birth_date_reason),
                    message=f"Ошибка даты рождения связанного лица: {rel_bdate_err}",
                    severity=ValidationSeverity.ERROR,
                )
            )
        if rel_snils and rel_f and rel_n and rel_bdate:
            related_persons.append(
                RelatedPerson(
                    snils=rel_snils,
                    family_name=rel_f,
                    first_name=rel_n,
                    patronymic=rel_p,
                    birth_date=rel_bdate,
                )
            )

    # Reason dates if present
    reason_date_str: str | None = None
    if record.reason_date:
        reason_date_str, _ = normalize_date(record.reason_date)

    # Check for blocking errors
    has_fatal_error = any(i.severity == ValidationSeverity.ERROR for i in issues)
    if has_fatal_error or not snils or not birth_date or not dec_date or not start_date:
        return None, issues

    # Separate transport record GUID (Решение_ИДЗаписи) from persistent measure UUID (ИДМеры):
    # - Решение_ИДЗаписи gets a fresh UUIDv4 on every export so re-uploads after FLK fixes never collide;
    # - Решение_СведенияОНазначении_ИДМеры preserves the historical EGISSO UUID (or deterministic UUIDv5).
    measure_id = (
        next((v.strip() for v in (record.assignment_fact_uuid, record.fact_id) if v and is_uuid_str(v)), None)
        or str(
            uuid.uuid5(
                uuid.NAMESPACE_OID,
                f"{record.file_source}:{record.row_index}:{snils}:{dec_date}:{start_date}",
            )
        )
    )
    decision_id = str(uuid.uuid4())
    if record.reason_num:
        decision_num = record.reason_num
    elif record.fact_id and not is_uuid_str(record.fact_id):
        decision_num = record.fact_id
    else:
        decision_num = f"РЕШ-{dec_date.replace('-', '')}-{record.row_index:04d}"

    # Organization requisites (strict xs:choice: EITHER ID ОНМСЗ OR INN/KPP/OGRN, never both)
    explicit_onmsz_id = config.onmsz_id.strip()
    has_config_requisites = bool(
        config.onmsz_inn.strip() and config.onmsz_kpp.strip() and config.onmsz_ogrn.strip()
    )
    if explicit_onmsz_id:
        id_onmsz = explicit_onmsz_id
        inn = None
        kpp = None
        ogrn = None
    elif has_config_requisites:
        id_onmsz = ""
        inn = config.onmsz_inn.strip()
        kpp = config.onmsz_kpp.strip()
        ogrn = config.onmsz_ogrn.strip()
    else:
        id_onmsz = normalize_onmsz_id(onmsz_code) if onmsz_code else ""
        inn = config.onmsz_inn.strip() if config.onmsz_inn.strip() else None
        kpp = config.onmsz_kpp.strip() if config.onmsz_kpp.strip() else None
        ogrn = config.onmsz_ogrn.strip() if config.onmsz_ogrn.strip() else None

    # Measure codes: TMSZ and LMSZ
    if config.code_tmsz.strip():
        code_msz = config.code_tmsz.strip()
    elif record.lmsz_provider_code:
        code_msz = record.lmsz_provider_code
    elif record.lmsz_id and not is_uuid_str(record.lmsz_id):
        code_msz = record.lmsz_id
    else:
        code_msz = id_onmsz or "220119"

    if is_uuid_str(record.lmsz_id):
        code_lmsz = record.lmsz_id
    else:
        code_lmsz = str(
            uuid.uuid5(
                uuid.NAMESPACE_OID,
                f"LMSZ:{id_onmsz or config.onmsz_inn or 'default'}:{record.lmsz_id or '0000'}",
            )
        )
    lmsz_code_num = config.code_lmsz_num.strip() if config.code_lmsz_num.strip() else None
    category_code_num = config.code_category_num.strip() if config.code_category_num.strip() else None
    local_category_code = (
        config.code_category_num.strip()
        if config.code_category_num.strip()
        else (category_id if is_uuid_str(category_id) else None)
    )

    # Check mapping rules if available
    matched_rule = find_matching_rule(record, config.mapping_rules) if config.mapping_rules else None
    if matched_rule:
        if matched_rule.lmsz_uuid:
            code_lmsz = matched_rule.lmsz_uuid
        if matched_rule.lmsz_code:
            lmsz_code_num = normalize_code_num(matched_rule.lmsz_code)
        if matched_rule.category_uuid:
            category_id = matched_rule.category_uuid
        if matched_rule.category_code:
            cat_code_norm = normalize_code_num(matched_rule.category_code)
            category_code_num = cat_code_norm
            local_category_code = cat_code_norm
        if matched_rule.onmsz_code and not explicit_onmsz_id and not has_config_requisites:
            id_onmsz = normalize_onmsz_id(matched_rule.onmsz_code)
        if matched_rule.tmsz_code:
            code_msz = normalize_code_num(matched_rule.tmsz_code)
    elif config.mapping_rules:
        issues.append(
            ValidationIssue(
                file_source=record.file_source,
                row_index=record.row_index,
                field_name="LMSZID/categoryID",
                value=f"LMSZ={record.lmsz_id}, CAT={record.category_id}",
                message="Мера или категория не найдены в справочнике соответствия (маппинга)",
                severity=ValidationSeverity.WARNING,
            )
        )

    assignment_form = (
        normalize_form_code(record.form_code, default=config.assignment_form)
        if record.form_code
        else config.assignment_form
    )
    periodicity = config.periodicity or "2"
    funding_source = config.funding_source or "5"
    decision_basis = config.decision_basis or "1"
    monetization_val = monetization_flag if monetization_flag is not None else True

    period_id = f"{decision_id}_P1"
    region_code = resolve_region_code(oktmo, config.default_region_code)

    period = EcpPeriod(
        id_period=period_id,
        date_start=start_date,
        date_finish=finish_date,
        amount=amount_str,
        measury_code=measury,
        assignment_form=assignment_form,
        equivalent_amount=eq_amount_str,
        monetization=monetization_val,
        comment=record.comment,
        content=record.content,
    )

    decision = EcpDecision(
        id_decision=decision_id,
        id_statement=None,
        id_onmsz=id_onmsz,
        inn=inn,
        kpp=kpp,
        ogrn=ogrn,
        id_category=category_id,
        snils_recipient=snils,
        family_name=f_name,
        first_name=n_name,
        patronymic=p_name,
        birth_date=birth_date,
        gender=gender,
        oktmo=oktmo,
        document_type="3",
        action_type="1",
        decision_basis=decision_basis,
        decision_type="01",
        decision_date=dec_date,
        date_start=start_date,
        date_finish=finish_date,
        assignment_form=assignment_form,
        periodicity=periodicity,
        funding_source=funding_source,
        id_measure=measure_id,
        region_code=region_code,
        code_msz=code_msz,
        code_lmsz=code_lmsz,
        lmsz_code_num=lmsz_code_num,
        category_code_num=category_code_num,
        local_category_code=local_category_code,
        reason_type=record.reason_type,
        reason_title=record.reason_title,
        reason_date=reason_date_str,
        reason_num=decision_num,
        is_historical=config.is_historical,
        periods=[period],
        related_persons=related_persons,
        source_file=record.file_source,
        source_row=record.row_index,
    )

    return decision, issues
