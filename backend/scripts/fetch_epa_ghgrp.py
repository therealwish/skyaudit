"""Download the latest official EPA GHGRP facility-level workbook to CSV."""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from pyxlsb import open_workbook as open_binary_workbook

EPA_DATASETS_PAGE = "https://www.epa.gov/ghgreporting/ghg-reporting-program-data-sets"
USER_AGENT = "SkyAudit/0.1 (public GHGRP dataset downloader)"
PARENT_COMPANY_PATTERN = re.compile(
    r"""https://www\.epa\.gov/system/files/other-files/[^"' ]+ghgp_data_parent_company\.xlsb""",
    re.IGNORECASE,
)
ALIASES = {
    "facility_id": ("facility id", "facility id.", "ghgrp id", "epa facility id"),
    "name": ("facility name", "ghgrp facility name"),
    "operator": ("parent companies", "reported parent company", "operator"),
    "lat": ("latitude", "facility latitude", "reported latitude"),
    "lon": ("longitude", "facility longitude", "reported longitude"),
    "emissions_mt_co2e": (
        "total emissions (mt co2e)",
        "total reported emissions",
        "total reported direct emissions",
        "total reported emissions from onshore oil & gas production",
        "total reported emissions from gathering & boosting",
        "reported emissions (mt co2e)",
        "co2 equivalent emissions",
    ),
}


def _download(url: str, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        destination.write_bytes(response.read())


def _dataset_url() -> str:
    request = urllib.request.Request(EPA_DATASETS_PAGE, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        html = response.read().decode("utf-8", errors="replace")
    match = re.search(
        r"""https://www\.epa\.gov/system/files/other-files/[^"' ]+data_summary_spreadsheets\.zip""",
        html,
        re.IGNORECASE,
    )
    if not match:
        raise RuntimeError("EPA’s official GHGRP data page did not expose a spreadsheet ZIP.")
    return match.group(0).replace("&amp;", "&")


def _parent_company_url() -> str:
    request = urllib.request.Request(EPA_DATASETS_PAGE, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        html = response.read().decode("utf-8", errors="replace")
    match = PARENT_COMPANY_PATTERN.search(html)
    if not match:
        raise RuntimeError("EPA’s official GHGRP page did not expose its parent-company workbook.")
    return match.group(0).replace("&amp;", "&")


def _normalized(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").strip().lower()).strip()


def _column_map(headers: list[Any]) -> dict[str, int]:
    normalized = [_normalized(header) for header in headers]
    found = {}
    for field, aliases in ALIASES.items():
        for index, name in enumerate(normalized):
            normalized_aliases = {
                re.sub(r"[^a-z0-9]+", " ", alias.strip().lower()).strip()
                for alias in aliases
            }
            if name in normalized_aliases:
                found[field] = index
                break
    if "facility_id" not in found or "name" not in found or "lat" not in found or "lon" not in found:
        return {}
    return found


def _find_sheet(workbook: Any) -> tuple[Any, int, dict[str, int]]:
    for worksheet in workbook.worksheets:
        for header_row, row in enumerate(
            worksheet.iter_rows(min_row=1, max_row=min(10, worksheet.max_row), values_only=True),
            start=1,
        ):
            columns = _column_map(list(row))
            if columns:
                return worksheet, header_row, columns
    raise RuntimeError(
        "No worksheet with facility ID, name, latitude, and longitude columns was found. "
        "Review EPA’s current workbook format before exporting."
    )


def _state_column(headers: list[Any]) -> int | None:
    for index, header in enumerate(headers):
        if _normalized(header) in ("state", "state abbreviation", "reported state"):
            return index
    return None


def _sector_column(headers: list[Any]) -> int | None:
    for index, header in enumerate(headers):
        if _normalized(header) in ("industry type sectors", "industry sectors"):
            return index
    return None


def _facility_id(value: Any) -> str:
    if value is None:
        return ""
    try:
        numeric = float(value)
        if numeric.is_integer():
            return str(int(numeric))
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _parent_company_map(path: Path, year: str) -> dict[str, list[str]]:
    with open_binary_workbook(str(path)) as workbook:
        if year not in workbook.sheets:
            raise RuntimeError(
                f"EPA parent-company workbook has no reporting-year sheet {year}."
            )
        companies: dict[str, list[str]] = {}
        with workbook.get_sheet(year) as worksheet:
            rows = worksheet.rows(sparse=False)
            headers = [str(cell.v or "").strip().upper() for cell in next(rows)]
            try:
                id_index = headers.index("GHGRP FACILITY ID")
                company_index = headers.index("PARENT COMPANY NAME")
            except ValueError as error:
                raise RuntimeError(
                    "EPA parent-company worksheet is missing its facility ID or parent-name field."
                ) from error
            for row in rows:
                values = [cell.v for cell in row]
                facility_id = _facility_id(values[id_index] if id_index < len(values) else None)
                company = (
                    str(values[company_index]).strip()
                    if company_index < len(values) and values[company_index] is not None
                    else ""
                )
                if facility_id and company and company not in companies.setdefault(facility_id, []):
                    companies[facility_id].append(company)
        return companies


def export_facilities(output: Path, states: set[str] | None = None) -> int:
    states = states or {"TX", "NM"}
    archive_url = _dataset_url()
    parent_url = _parent_company_url()
    with tempfile.TemporaryDirectory(prefix="skyaudit-epa-") as directory:
        archive = Path(directory) / "ghgrp.zip"
        parent_workbook_path = Path(directory) / "parent_company.xlsb"
        _download(archive_url, archive)
        _download(parent_url, parent_workbook_path)
        with zipfile.ZipFile(archive) as source:
            names = [
                name
                for name in source.namelist()
                if re.fullmatch(r"ghgp_data_\d{4}\.xlsx", Path(name).name, re.I)
            ]
            if not names:
                raise RuntimeError("EPA archive contains no annual facility workbook.")
            workbook_name = max(names, key=lambda name: int(re.search(r"\d{4}", name).group()))
            reporting_year = Path(workbook_name).stem.rsplit("_", 1)[-1]
            workbook_path = Path(directory) / Path(workbook_name).name
            workbook_path.write_bytes(source.read(workbook_name))

        parent_companies = _parent_company_map(parent_workbook_path, reporting_year)
        workbook = load_workbook(workbook_path, read_only=True, data_only=True)
        try:
            if "Direct Point Emitters" not in workbook.sheetnames:
                raise RuntimeError("EPA workbook has no Direct Point Emitters worksheet.")
            selected_sheets = [
                sheet
                for sheet in (
                    "Direct Point Emitters",
                    "Onshore Oil & Gas Prod.",
                    "Gathering & Boosting",
                )
                if sheet in workbook.sheetnames
            ]
            exports: dict[str, tuple[Any, ...]] = {}
            for sheet_name in selected_sheets:
                worksheet = workbook[sheet_name]
                detected = None
                for header_row, row in enumerate(
                    worksheet.iter_rows(
                        min_row=1,
                        max_row=min(10, worksheet.max_row),
                        values_only=True,
                    ),
                    start=1,
                ):
                    columns = _column_map(list(row))
                    state_index = _state_column(list(row))
                    if columns and state_index is not None:
                        detected = (header_row, list(row), columns, state_index)
                        break
                if detected is None:
                    raise RuntimeError(
                        f"EPA worksheet {sheet_name!r} lacks facility, coordinate, or state columns."
                    )
                header_row, headers, columns, state_index = detected
                operator_index = columns.get("operator")
                emissions_index = columns.get("emissions_mt_co2e")
                sector_index = _sector_column(headers)
                if sheet_name == "Direct Point Emitters" and sector_index is None:
                    raise RuntimeError(
                        "EPA Direct Point Emitters worksheet has no industry-sector field."
                    )
                for row in worksheet.iter_rows(
                    min_row=header_row + 1, values_only=True
                ):
                    try:
                        state = str(row[state_index]).strip().upper()
                        if state not in states:
                            continue
                        if (
                            sheet_name == "Direct Point Emitters"
                            and not re.search(
                                r"petroleum|natural gas|oil and gas",
                                str(row[sector_index] or ""),
                                re.IGNORECASE,
                            )
                        ):
                            continue
                        lat = float(row[columns["lat"]])
                        lon = float(row[columns["lon"]])
                        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
                            continue
                        facility_id = _facility_id(row[columns["facility_id"]])
                        if not facility_id or facility_id.lower() == "none":
                            continue
                        emissions = (
                            row[emissions_index]
                            if emissions_index is not None
                            else ""
                        )
                        record = (
                            facility_id,
                            row[columns["name"]],
                            "; ".join(parent_companies.get(facility_id, []))
                            if parent_companies.get(facility_id)
                            else (
                                row[operator_index]
                                if operator_index is not None
                                else ""
                            ),
                            lat,
                            lon,
                            emissions if emissions is not None else "",
                            Path(workbook_name).stem.rsplit("_", 1)[-1],
                            f"{archive_url}; {parent_url}",
                        )
                        existing = exports.get(facility_id)
                        if existing is None or (
                            emissions not in (None, "")
                            and (
                                existing[5] in (None, "")
                                or float(emissions) > float(existing[5])
                            )
                        ):
                            exports[facility_id] = record
                    except (TypeError, ValueError, IndexError):
                        continue

            if not exports:
                raise RuntimeError(
                    "EPA workbook produced no TX/NM oil-and-gas facility rows with coordinates."
                )
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("w", newline="", encoding="utf-8") as file:
                import csv

                writer = csv.writer(file)
                writer.writerow(
                    [
                        "facility_id",
                        "name",
                        "operator",
                        "lat",
                        "lon",
                        "emissions_mt_co2e",
                        "reporting_year",
                        "source",
                    ]
                )
                writer.writerows(exports.values())
            return len(exports)
        finally:
            workbook.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data" / "epa_facilities.csv",
    )
    args = parser.parse_args()
    try:
        count = export_facilities(args.output)
    except Exception as error:
        print(f"EPA GHGRP export failed: {error}", file=sys.stderr)
        return 1
    print(f"Exported {count} real EPA GHGRP facilities to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
