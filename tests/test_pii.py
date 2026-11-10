import re

from hydro.services.pii import mask_personal_data


def test_masks_email_phone_and_citizen_id() -> None:
    masked = mask_personal_data(
        "Liên hệ an.nv@nhamay.vn, 0912 345 678 hoặc +84 912345678; CCCD 001203004567."
    )
    assert "an.nv" not in masked.text
    assert "0912" not in masked.text and "912345678" not in masked.text
    assert "001203004567" not in masked.text
    assert masked.counts == {"EMAIL": 1, "CCCD": 1, "SĐT": 2}


def test_technical_numbers_are_not_masked() -> None:
    text = "Áp lực 6,3 MPa; mực nước 215,4 m; tổ máy H1 công suất 120 MW; mã 2024-0115."
    assert mask_personal_data(text).text == text


def test_extra_patterns_mask_employee_codes() -> None:
    masked = mask_personal_data("Nhân viên NV00123 hỏi phép", {"MÃ_NV": re.compile(r"NV\d{5}")})
    assert masked.text == "Nhân viên [MÃ_NV] hỏi phép"
