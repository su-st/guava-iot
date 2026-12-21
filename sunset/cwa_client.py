
"""氣象署日出日沒資料取得，預設禁止網路連線。"""

import json
import os
from datetime import date, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import (
    Request,
    HTTPRedirectHandler,
    build_opener
)


CWA_URL = (
    "https://opendata.cwa.gov.tw"
    "/api/v1/rest/datastore/A-B0062-001"
)

MAX_RESPONSE_BYTES = 8 * 1024 * 1024


class CwaFetchError(RuntimeError):
    """氣象署資料取得失敗。"""


class NoRedirect(HTTPRedirectHandler):
    """禁止轉址，避免將授權資料轉交其他網址。"""

    def redirect_request(
        self, req, fp, code, msg, headers, newurl
    ):
        return None


def fetch_cwa_payload(
    county: str,
    start_day: date,
    end_day: date,
    *,
    allow_network: bool = False
) -> dict:
    """取得指定縣市及日期範圍的官方資料。"""

    if not allow_network:
        raise CwaFetchError("網路取得功能未啟用")

    if not isinstance(county, str) or not county.strip():
        raise ValueError("必須指定縣市")

    if start_day > end_day:
        raise ValueError("起始日期不得晚於結束日期")

    api_key = os.environ.get("CWA_API_KEY", "").strip()

    if not api_key:
        raise CwaFetchError("尚未設定氣象署授權碼")

    params = urlencode({
        "format": "JSON",
        "CountyName": county,
        "timeFrom": start_day.isoformat(),
        "timeTo": (end_day + timedelta(days=1)).isoformat()
    })

    request = Request(
        f"{CWA_URL}?{params}",
        headers={
            "Authorization": api_key,
            "Accept": "application/json"
        }
    )

    try:
        opener = build_opener(NoRedirect())

        with opener.open(request, timeout=10) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)

    except HTTPError as error:
        raise CwaFetchError(
            f"氣象署 HTTP 錯誤：{error.code}"
        ) from None

    except (URLError, TimeoutError, OSError):
        raise CwaFetchError(
            "氣象署連線失敗或逾時"
        ) from None

    if len(raw) > MAX_RESPONSE_BYTES:
        raise CwaFetchError("官方回傳資料超出容量限制")

    try:
        payload = json.loads(raw)

    except (ValueError, UnicodeDecodeError):
        raise CwaFetchError(
            "官方回傳資料不是有效 JSON"
        ) from None

    if not isinstance(payload, dict):
        raise CwaFetchError("官方資料結構錯誤")

    success = payload.get("success")

    if success is not True and success != "true":
        raise CwaFetchError("官方服務回報資料取得失敗")

    return payload
