"""BB Academy Parent App API -- one module per app screen.

Base URL:  https://<site>/api/method/bb_tution_management.mobile_api.<module>.<function>
Auth:      header `X-Parent-Token: <token from auth.login>`
Responses: Frappe's usual {"message": {...}}; errors carry HTTP 401 (sign in
           again), 403 (not your child), 417 (validation, show the text),
           429 (too many attempts).

    auth.py          Splash + Login       get_app_config, login, change_password, logout
                                          (send_otp, verify_otp: off until otp_enabled)
    home.py          Home                 get_children, get_dashboard
    reached_home.py  Reached Home         get_status, confirm, get_history
    profile.py       Student Profile      get_profile, get_photo
    home_location.py Home Location (map)  get_home_location, set_home_location
    attendance.py    Attendance           get_attendance
    performance.py   Performance          get_performance
    class_tests.py   Tests                get_tests, get_test
    toppers.py       Rank & Toppers       get_rank, get_topper_photo
    behaviour.py     Behaviour            get_behaviour
    discipline.py    Discipline           get_discipline
    fees.py          Fees & Receipts      get_fees, get_receipts, download_receipt
    account.py       Settings             get_account, update_device, logout_all_devices
    utils.py         shared: token check, sibling lookup, helpers (no endpoints)
"""
