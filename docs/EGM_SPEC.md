# Anki AI Supporter — Bản Thiết Kế Kỹ Thuật & UX Tinh Gọn (EGM Specification v2.0)

> [!IMPORTANT]
> **Biên bản Đối chất EGM (v2.0 — Ultra-Compact 1-Click UI & Strict OAuth Session Isolation)**:
> 1. **Cô lập tuyệt đối phiên OAuth trên Add-on (`Strict Add-on OAuth Vault Isolation`)**:
>    - Add-on **KHÔNG** quét, **KHÔNG** đọc, **KHÔNG** dùng chung và **KHÔNG** ghi đè bất kỳ file chứng thực bên ngoài nào trên máy (`~/.antigravity_tools/accounts/*.json`, `~/.codex/auth.json`, `~/.codex/.cockpit_codex_auth.json`, `~/.codex/config.toml`).
>    - Mọi phiên đăng nhập OAuth2 PKCE trên add-on được lưu **độc quyền** trong kho riêng của add-on tại `anki_ai_supporter/user_files/oauth_vault.json` kèm `addon_instance_id` riêng biệt, ép chọn tài khoản rõ ràng khi đăng nhập (`prompt=select_account consent` / `prompt=login`) và có nút **Đăng xuất / Xóa phiên riêng biệt (Logout & Revoke)** ngay trên giao diện.
> 2. **Giao diện Siêu Gọn 1 Dòng (Slim 1-Row Inline Bar) & Thao tác 1 Chạm (1-Click Flow)**:
>    - **Xóa bỏ tình trạng tự bung `QDockWidget` 360px 4 khung khi khởi động Anki** gây chật màn hình.
>    - **Khung Box AI trên Deck Browser** thu gọn thành **1 thanh Pill Bar duy nhất (`max-width: 680px`, cao `~38px`)**: `[✨ AI] [Deck ▾] [Nguồn ▾] [Model ▾] [Nhập từ hoặc để trống... (Enter = Tạo)] [⚡ +1 Từ] [📚] [⚙️]`.
>    - **Thanh AI trong cửa sổ Add/Edit (`EditorAIBoxWidget`)** thu gọn thành **1 dải Toolbar mỏng `34px` duy nhất**: bỏ ô nhập từ trùng lặp (đọc trực tiếp từ ô đầu tiên của thẻ Anki), bấm `⚡ AI Fill` (`Ctrl+Shift+G`) hoặc `+1 Từ Mới` là tự điền toàn bộ trường chỉ với **1 cú nhấp**.

---

## 1. Mục tiêu & Triết lý Thiết kế (Ultra-Compact & Isolated OAuth)

**Anki AI Supporter** là add-on dành cho Anki Desktop (Qt6 / Python 3.11+) giúp người dùng tạo thẻ từ vựng mới vào Deck, tự động điền toàn bộ trường (Auto-Fill Fields) và sinh thẻ hàng loạt với giao diện **siêu gọn (1 dòng)** và **phiên OAuth độc lập 100%**.

### Nguyên tắc cốt lõi
1. **Giao diện Siêu Gọn — Thao tác 1 Chạm (1-Click Minimal Footprint)**:
   - **Thanh Pill Bar 1 dòng ngay ở màn hình Deck Browser**:
     - Chọn `Deck` -> Gõ từ vựng rồi nhấn `Enter` (hoặc để trống và bấm **`⚡ +1 Từ`**) -> AI tự động nhận diện Note Type của Deck (ví dụ `TOEIC` -> `TOEIC2-1f46c-18779` gồm 12 trường), đối chiếu danh sách từ đã có để chống trùng, tạo thẻ mới và thêm thẳng vào Deck chỉ bằng **1 thao tác duy nhất**.
   - **Thanh 1 dòng trong cửa sổ Add/Edit thẻ (`EditorAIBoxWidget`)**:
     - Gõ từ vào ô đầu tiên của Anki -> Bấm **`⚡ AI Fill`** (`Ctrl+Shift+G`) -> Tự điền toàn bộ các trường còn lại.
     - Hoặc bấm **`+1 Từ Mới`** ngay trên thanh -> AI tự chọn 1 từ mới chưa có trong Deck và điền đủ mọi trường.
   - **AI Deck Studio (`Ctrl+Shift+A`)**: Hộp thoại gọn gàng (`840x560`) cho phép tạo hàng loạt thẻ kèm nút **`⚡ Tạo & Lưu thẳng (1-Click)`** hoặc xem bảng Preview trước khi lưu.
2. **Cô lập 100% Phiên Đăng Nhập OAuth (`user_files/oauth_vault.json`)**:
   - **Chế độ 1 — Antigravity OAuth (Phiên riêng trên Add-on)**:
     - Đăng nhập qua trình duyệt bằng luồng OAuth2 PKCE Loopback (`http://127.0.0.1:<ephemeral_port>/oauth-callback`) với `prompt=select_account consent`.
     - Token (`access_token`, `refresh_token`, `project_id`) được lưu **duy nhất** trong `anki_ai_supporter/user_files/oauth_vault.json`, hoàn toàn tách biệt với CLI/IDE hay bất kỳ công cụ nào khác trên máy.
   - **Chế độ 2 — OpenAI Codex OAuth (Phiên riêng trên Add-on)**:
     - Đăng nhập qua trình duyệt bằng luồng OAuth2 PKCE Loopback (`prompt=login`, kiểm tra chặt chẽ `state` chống CSRF, tự động fallback cổng loopback nếu cổng `1455` đang bận).
     - Lưu token độc lập trong `anki_ai_supporter/user_files/oauth_vault.json`, không đọc hay dùng chung `~/.codex/auth.json` hoặc `~/.codex/config.toml`.
   - **Chế độ 3 — Custom Base URL / API Key**:
     - Kết nối tới bất kỳ endpoint chuẩn OpenAI (`/v1/chat/completions`, `/v1/responses`) với `Base URL` và `API Key` riêng của add-on (tuyệt đối không rò rỉ hay chèn header từ các công cụ khác).

---

## 2. Kiến trúc Module (`anki_ai_supporter/`)

```mermaid
flowchart TD
    subgraph UI["Tầng Giao diện Siêu Gọn (PyQt6 / aqt)"]
        DeckBar["Slim 1-Row Deck Browser Pill Bar (max-width 680px)"]
        EditorStrip["Slim 1-Row Editor Strip (⚡ AI Fill + +1 Từ Mới + Model ▾)"]
        StudioDlg["Compact AI Deck Studio (840x560 — 1-Click & Preview)"]
        SettingsDlg["Compact OAuth & Model Settings (560x440 — Login/Logout Riêng)"]
    end

    subgraph Core["Tầng Điều phối & Học Mẫu Thẻ"]
        CardGen["CardGenerator (Tự nhận diện 12 Fields + Clone mẫu thẻ + Chống trùng)"]
        Worker["QThread Async AI Worker (Không khóa giao diện Anki)"]
    end

    subgraph Auth["Kho OAuth Cô lập Độc quyền (Add-on Isolated Vault)"]
        Vault["user_files/oauth_vault.json (Isolated Add-on Sessions Only)"]
        AgOAuth["Antigravity OAuth2 PKCE (select_account + Revoke/Logout)"]
        CodexOAuth["Codex OAuth2 PKCE (login + State Check + Logout)"]
        CustomUrl["Custom Base URL Client (Zero Credential Leakage)"]
    end

    DeckBar --> Worker
    EditorStrip --> Worker
    StudioDlg --> Worker
    Worker --> CardGen
    CardGen --> AgOAuth
    CardGen --> CodexOAuth
    CardGen --> CustomUrl
    AgOAuth <--> Vault
    CodexOAuth <--> Vault
    SettingsDlg <--> Vault
```

---

## 3. Đối chiếu Thay đổi sau Đối chất EGM (Before vs. After)

| Hạng mục | Trước đối chất EGM (v1.0 — Bị phản ánh) | Sau đối chất EGM (v2.0 — Đã khắc phục triệt để) |
| :--- | :--- | :--- |
| **Phiên đăng nhập OAuth** | Tự động quét & ghi đè `~/.antigravity_tools/accounts/*.json`, đọc `~/.codex/auth.json` và `~/.codex/config.toml`; chèn ké header của `~/.codex` vào `custom_base_url`. | **Cô lập 100%** trong `anki_ai_supporter/user_files/oauth_vault.json`. Không đọc/ghi bất kỳ file nào ngoài thư mục add-on. Ép `prompt=select_account consent` và có nút **Đăng xuất / Xóa phiên**. |
| **Màn hình chính Anki khi mở** | Tự động bung `QDockWidget` rộng `360px` (4 khung lớn) ở bên phải **cùng lúc** với khung HTML `880px` 5 tầng giữa màn hình. | **Không tự bung Dock bên phải**. Chỉ hiển thị **1 thanh Pill Bar mỏng 1 dòng (`max-width: 680px`, cao `38px`)** cực gọn dưới danh sách Deck. |
| **Thao tác tạo thẻ trên Deck Browser** | Phải chọn 3 dropdown, gõ từ, chọn giữa 4 nút dài dòng, hoặc mở Dock cuộn qua 4 khung rồi bấm Lưu. | **1 thao tác duy nhất**: Gõ từ + nhấn `Enter` (hoặc bấm `⚡ +1 Từ`) là tạo và lưu thẳng vào Deck, hiện dòng tóm tắt 1 dòng gọn nhẹ. |
| **Khung AI trong cửa sổ Add/Edit** | Khung 3 tầng viền dày `2px`, có thêm ô nhập từ vựng riêng bị trùng với ô nhập thẻ của Anki + 2 nút trùng trên thanh công cụ. | **Thanh 1 dòng `34px`**: Bỏ ô nhập từ thừa; đọc trực tiếp từ trường đầu tiên của thẻ Anki. Bấm `⚡ AI Fill` (`Ctrl+Shift+G`) hoặc `+1 Từ Mới` là điền ngay. |
| **Cửa sổ Settings & Studio** | Kích thước quá to (`720x600` và `1000x740`), nhiều chữ giải thích rườm rà, popup `showInfo` chặn thao tác. | Thu gọn còn `560x440` và `840x560`, tự lưu ngay khi đăng nhập OAuth xong, bỏ popup chặn màn hình, thêm nút `⚡ Tạo & Lưu thẳng (1-Click)`. |
| **Chuyển sang Tab `Custom Base URL` & Model List (v2.1)** | Gọi mạng đồng bộ (`urllib` 6s x 2 lần vào `localhost:50298`) ngay trên luồng UI chính khiến Anki đơ 4–8 giây khi bấm tab; danh sách model kèm các tên đoán mò (`gpt-5.6-sol`, `gpt-6-astra`). | **Chuyển tab 0ms tức thì** (tách `get_cached_models` 0ms khỏi `fetch_models_live` chạy nền `AsyncTaskWorker` + fast-probe IPv4 loopback `<0.3s`); xóa sạch mọi model đoán mò và **tự động fetch model thật** từ Cloud Code `v1internal:fetchAvailableModels`, Codex `/backend-api/codex/models`, hoặc `{base_url}/models`. |
| **Luồng Đăng nhập OAuth (v2.1)** | Tự động gọi `webbrowser.open(...)` mở thẳng trình duyệt mặc định của hệ điều hành, gây bất tiện khi muốn đăng nhập bằng profile trình duyệt riêng. | **Không tự mở trình duyệt**: Khi bấm Đăng nhập OAuth, hiển thị ngay khung **Link Đăng nhập OAuth** kèm nút **`Copy Link`** để dán vào bất kỳ trình duyệt/profile nào (hỗ trợ cả tự bắt callback loopback lẫn dán URL callback thủ công). |
| **Rule Mặc định Tạo Thẻ & Deck Mới (v2.1)** | Thẻ mới dễ thiếu file thật trong `collection.media` (vỡ ảnh/thiếu âm thanh), tạo Deck mới rơi về mẫu `Basic` 2 trường đơn sơ. | **Rule mặc định bắt buộc (`media_enrichment.py`)**: Mọi thẻ và mọi Deck mới đều tự động áp mẫu 12 trường giàu ngữ cảnh kèm tải/lưu **file thật vào `collection.media`**: **Ảnh minh họa (`.jpg`/`.png`) + 2 Câu ví dụ song ngữ + Voice phát âm (`.mp3`) cho cả từ vựng lẫn câu ví dụ**. |

---

## 4. Biên bản Đối chất Phản biện EGM v2.2 (Kiểm toán Hình học Qt6 & Độ tương phản WCAG 2.1 AA)

Trong vòng kiểm toán thực nghiệm bằng **PyQt6 thật (`QT_QPA_PLATFORM=offscreen`)** trên cả hai chế độ **Light Mode** và **Dark Mode** kèm dữ liệu thực tế (tên Deck dài 60+ ký tự, tên Model dài, thẻ 12 trường TOEIC, trạng thái mở khung OAuth Link và Error Banner đồng thời), 6 nhóm lỗi hình học & tương phản gốc đã được phát hiện và xử lý triệt để:

| # | Lỗi gốc phát hiện khi kiểm toán PyQt6 (Root Cause) | Hậu quả thực tế trên giao diện | Biện pháp khắc phục EGM v2.2 |
| :--- | :--- | :--- | :--- |
| **1** | **Khung OAuth Link (`ag_oauth_link_frame`, `codex_oauth_link_frame`) bị ép xẹp xuống `0px`** khi mở trong `SettingsDialog` (`560x440`), kết hợp xung đột `padding` QSS với `setContentsMargins` và `QComboBox QLineEdit` nội bộ bị nén còn `16px`. | Người dùng bấm *Đăng nhập OAuth* nhưng không thấy ô URL copy hoặc nút dán mã callback; ô nhập Model/Base URL bị cắt chữ. | Nâng kích thước chuẩn `SettingsDialog` (`min 620x520`, mặc định `650x560`), ép `QSizePolicy.Fixed` theo chiều dọc cho `oauthLinkCard`, `setMinimumHeight(30)` cho toàn bộ input/button bên trong, thêm `_sync_dialog_geometry()` tự nới chiều cao khi mở khung OAuth/Banner, và reset `QComboBox QLineEdit / QSpinBox QLineEdit { padding: 0; border: none; min-height: 0; }`. |
| **2** | **Icon Tab đang chọn bị tàng hình** trong `SettingsDialog` (vẽ icon cùng màu nền `primary` hoặc không đổi màu khi chuyển tab). | Tab đang active chỉ thấy chữ mà mất biểu tượng vector bên cạnh. | Bổ sung `_update_tab_icons()` đồng bộ mỗi lần tạo UI, tải config và chuyển tab: tab active dùng `t["on_primary"]`, các tab còn lại dùng `t["muted_foreground"]`. |
| **3** | **Hardcode màu icon `#FFFFFF` trên toàn bộ nút CTA/Primary ở Dark Mode** (`studio_dialog.py`, `quick_box.py`, `editor_integration.py`, `settings_dialog.py`). | Ở Dark Mode, nền nút là Teal sáng (`#14B8A6`) / Cam sáng (`#F97316`) với chữ tối (`on_primary` / `on_accent = #0F172A`), khiến icon `#FFFFFF` lệch tông và mất tương phản (`< 2.7:1`). | Loại bỏ 100% hardcode `"#FFFFFF"` trên icon nút; lấy động `t["on_primary"]` và `t["on_accent"]` theo theme hiện tại, đồng thời bổ sung `.anki-ai-pro-select option { background-color: card; color: foreground; }` để danh sách `<select>` đọc rõ trong Dark Mode. |
| **4** | **Vi phạm tỷ lệ tương phản WCAG 2.1 AA (`< 4.5:1`)** trên một số cặp màu nút chính/CTA ở Light Mode và màu lỗi `destructive` trên nền tối ở Dark Mode. | Chữ trắng trên Teal/Orange nhạt hoặc chữ đỏ tối trên nền `#1E293B` / `#450A0A` khó đọc trên màn hình độ sáng thấp. | Tinh chỉnh token `LIGHT_PALETTE` & `DARK_PALETTE` trong `theme.py` và đưa kiểm thử tự động `wcag_contrast_ratio >= 4.5` vào `scripts/verify_with_anki.py` cho tất cả 5 cặp cốt lõi (`foreground/background`, `on_primary/primary`, `on_accent/accent`, `destructive/card`, `destructive/destructive_bg`). |
| **5** | **Tràn ngang `minimumSizeHint` khổng lồ của `QComboBox`** (`StudioDialog` vọt lên `1964px`, `EditorAIBoxWidget` vọt lên `1005px`, `AIQuickDockWidget` `deck_combo` vọt lên `1010px`) do chính sách mặc định `AdjustToContents` khi gặp tên Deck/Model dài. | Ở `StudioDialog` các nút hành động bị nén còn `95px` và `tags_edit` xẹp còn `34px`; ở cửa sổ Add Card của Anki thanh AI kéo vỡ khung ngang và cắt dấu tiếng Việt theo chiều dọc. | Áp dụng `AdjustToMinimumContentsLengthWithIcon` + `setMinimumContentsLength(...)` + `view().setMinimumWidth(...)` cho toàn bộ `QComboBox` trên 3 bề mặt; nâng `StudioDialog` lên `min 860x560` (`resize 900x590`), cân `header_grid` stretch `(1:2, 3:3)`, rút gọn nhãn nút rõ ràng, cố định `tags_edit` `105–145px`; ép `EditorAIBoxWidget.status_label` dùng `QSizePolicy.Ignored` để `minimumSizeHint().width() <= 550` và tăng chiều cao nút/combo `min-height: 24px; max-height: 30px` chống cắt dấu tiếng Việt. |
| **6** | **Ô nhập liệu các trường trong `AIQuickDockWidget` bị bóp còn `93px`** do `QFormLayout` mặc định đặt nhãn trường (ví dụ `Example sentence (English):`) cùng hàng ngang với `QLineEdit` trong thanh Dock chỉ rộng `270–340px`. | Không thể đọc hoặc sửa nội dung 12 trường thẻ TOEIC bên trong Side Dock; ngoài ra `set_banner()` trước đây gọi lại `apply_pro_max_stylesheet(self)` toàn cục mỗi lần đổi trạng thái gây giật layout. | Chuyển `fields_form_layout` sang `QFormLayout.RowWrapPolicy.WrapAllRows` (`spacing=4`, `line.setMinimumHeight(28)`) giúp mỗi ô trường hưởng trọn chiều ngang `~240–250px`; đổi `set_banner()` sang `style().unpolish()` / `style().polish()` cục bộ trên `banner_frame`. |


---

## 5. Rule Mặc định Tiếng Trung + Pinyin (`v2.3 — Chinese + Pinyin Auto-Deck Engine`)

Khi người dùng tạo Deck Tiếng Trung mới (tên chứa `Chinese`, `Tiếng Trung`, `HSK`, `Mandarin`, `Pinyin`, `Hanzi`, `中文`, `汉语`, ...) hoặc nhập chữ Hán (`[\u4e00-\u9fff]`):
1. **Mẫu thẻ chuyên biệt 14 trường (`Anki AI Chinese (Hanzi + Pinyin + Image + Voice)`)**:
   - Trường đầy đủ: `Hanzi`, `Pinyin`, `HanViet`, `Word type`, `Vietnamese`, `Explanation`, `Suggestion`, `Example`, `Example Pinyin`, `Translation`, `Image`, `Pronouncing`, `Sound_a`, `Sound_b`.
   - Hiển thị **Chữ Hán cỡ lớn (`46px`) + Pinyin có dấu thanh điệu nổi bật + Badge Âm Hán-Việt + 2 câu ví dụ Chữ Hán kèm Pinyin từng câu + Ảnh minh họa + Voice tiếng Trung chuẩn (`zh-CN`)**.
   - Với Deck Tiếng Trung đang dùng mẫu 12 trường sẵn có (như Deck `Chinese`), AI tự động đưa Pinyin vào `Transcription`, `[Hán-Việt: ...]` vào `Explanation`, và gắn `<span class="ex-pinyin">...</span>` ngay dưới mỗi câu ví dụ trong `Example`.
2. **Chống ghi đè file Media & Voice chuẩn Mandarin (`zh-CN`)**:
   - `slugify_vocab(headword, fallback_hint=pinyin)` tạo tên file dạng `vocab_chinese_xuexi_<hash6>.mp3` (tách biệt cả từ đồng âm như `助 zhù` vs `住 zhù`), chấm dứt lỗi ghi đè `vocab_chinese_vocab.mp3`.
   - `fetch_pronunciation_mp3` tự động chuyển sang giọng phổ thông Trung Quốc (`tl=zh-CN`) và lọc sạch Pinyin trong ngoặc / `<span class="ex-pinyin">` trước khi đọc câu ví dụ `Sound_a`, `Sound_b`.
3. **Bật/tắt linh hoạt**: Toggle `Rule Tiếng Trung` ngay trong `Cài đặt Anki AI` (`default_card_rules.chinese_auto_pinyin` & `chinese_include_hanviet`, mặc định bật `True`).

---

## 6. Hỗ trợ Đa ngôn ngữ & Mặc định Tiếng Anh (`v2.4 — Zero-Dependency i18n & English Default`)

1. **Ngôn ngữ mặc định là Tiếng Anh (`"en"` / `"English"`)**:
   - Toàn bộ cấu hình mặc định (`config.json`, `config_manager.py`), giao diện menu Anki, thanh Deck Browser Pill Bar (`+1 Word`), Settings, Studio, Side Dock, và Editor Strip mặc định mở bằng **Tiếng Anh**.
   - Ngôn ngữ giải nghĩa thẻ học mặc định là `"English"` và cho phép tùy chọn tự do trên `SettingsDialog` / `StudioDialog` (`CARD_LANGUAGE_PRESETS`).
2. **Engine bản địa hóa thuần Python (`anki_ai_supporter/i18n.py`)**:
   - Hỗ trợ **8 ngôn ngữ giao diện** (`en`, `vi`, `zh`, `ja`, `ko`, `es`, `fr`, `de`) chuyển đổi trực tiếp trong `Anki AI Settings -> UI Language` (với fallback tự động về `"en"`).
3. **Tự nhận diện giọng đọc TTS đa ngôn ngữ & Media Slug không đụng độ (`media_enrichment.py`)**:
   - `detect_tts_language(text, language_hint)` tự động chọn đúng giọng phát âm (`en`, `zh-CN`, `ja`, `ko`, `fr`, `de`, `es`, `it`, `pt`, `ru`, `th`, `ar`, `vi`) cho từng từ và từng câu ví dụ.
   - `slugify_vocab` gắn hậu tố hash cho mọi hệ chữ non-ASCII (CJK, Hangul, Kana, Cyrillic, Arabic, Thai, Tiếng Việt có dấu) để không bao giờ ghi đè file trong `collection.media`.

---

## 7. Biên bản Đối chất EGM v2.5 — Chế độ Chat Hỏi Nghĩa (Word & Meaning Lookup Chat Mode)

Trong vòng đối chất EGM đa góc nhìn (`egm-design` + `egm-zoom-out` + `egm-codebase-details` + `egm-implementation-readiness`), phương án thêm **Chế độ Chat Hỏi Nghĩa** song song với tạo Deck/Flashcard đã được chốt theo 4 quyết định kiến trúc bắt buộc:

| Điểm đối chất EGM | Rủi ro nếu làm ngây thơ | Quyết định kiến trúc v2.5 |
| :--- | :--- | :--- |
| **1. Vị trí đặt Chat trên Slim Pill Bar (`max-width: 680px`)** | Nhồi thêm cụm nút chữ `"Thẻ \| Hỏi nghĩa"` vào thanh 1 dòng làm vỡ khung ngang trên tiếng Việt/Đức/Tây Ban Nha; DOM Deck Browser bị xóa khi `mw.deckBrowser.refresh()`. | Giữ `max-width: 680px; flex-wrap: nowrap;`; chỉ thêm **1 nút icon SVG (`message`, 28px)** bật/tắt chế độ hỏi nghĩa inline (gõ từ rồi bấm nút hoặc Enter -> mở khung `#anki-ai-lookup-panel` lưu trạng thái trên Python globals + nút **`Mở Dock`** / **`+ Lưu vào Deck`**). |
| **2. Widget Chat dùng chung (`MeaningChatPane` in `ui/chat_pane.py`)** | Nhân bản code chat ở cả Side Dock và StudioDialog, hoặc đặt Chat làm tab mặc định khiến `_field_editors` bị ẩn và hỏng kiểm toán hình học. | Tách **1 widget `MeaningChatPane` duy nhất** gắn vào `QStackedWidget` Page 1 của cả `AIQuickDockWidget` (`Tạo Thẻ \| Hỏi Nghĩa`) và `StudioDialog` (`Tạo Thẻ Hàng Loạt \| Chat Hỏi Nghĩa`). Page 0 (Tạo Thẻ) luôn là mặc định khi khởi tạo; có nút **`Dừng (Stop)`** (`cancel_event` + `_chat_seq`) và lịch sử trượt tối đa `16` tin nhắn / `12.000` ký tự. |
| **3. Đa lượt (Multi-turn) trên cả 3 Provider (`ai_client.py`)** | `chat_completion` chỉ nhận 1 turn; Gemini (`antigravity_oauth`) từ chối role `"assistant"` (đòi `"model"`) và 2 turn `"user"` liền nhau; Codex `/responses` từ chối `"input_text"` cho lịch sử `"assistant"` (đòi `"output_text"`) và lỗi SSE `response.failed` bị nuốt. | Bổ sung `AIClient.chat_messages(..., json_mode=False, cancel_check=...)` chuẩn hóa luân phiên `user`/`assistant`, ánh xạ `"assistant"` -> `"model"` (Gemini), `"output_text"` (Codex `/responses`), giữ nguyên `"messages"` (`/chat/completions`), và ngắt retry sớm với HTTP `400`/`401`. |
| **4. Cầu nối 1 chạm Chat → Flashcard chuẩn Media** | Parse thô câu trả lời Markdown thành thẻ sẽ mất ảnh minh họa, mất giọng đọc MP3 và mất rule 12–14 trường / Pinyin. | Chat giữ `json_mode=False` (Markdown sạch + `<!--anki_words:[...]-->` ẩn); bấm **`+ Lưu '<từ>'`** truyền headword + ngữ cảnh giải nghĩa vào `CardGenerator.autofill_note_fields(..., extra_instructions=...)` để tạo đủ trường + ảnh + voice MP3 và lưu thẳng vào Deck đang chọn. |

---

## 8. Biên bản Đối chất EGM v2.6 — Box Chat Độc Lập & Ra Lệnh Tạo Flashcard Trong Chat

Trong vòng đối chất EGM tiếp theo (`egm-design` + `egm-zoom-out` + `egm-codebase-details`), luồng chat được nâng cấp thành một **cửa sổ Box Chat phi mô-đun (modeless) riêng biệt** kèm khả năng **ra lệnh tạo flashcard trực tiếp bằng ngôn ngữ tự nhiên hoặc lệnh `/` ngay trong hội thoại**:

1. **Mở Box Chat độc lập (`ChatBoxDialog` in `ui/chat_dialog.py`)**:
   - Kích thước mặc định `480x600` (`min 420x480`), kiểu cửa sổ phi mô-đun (`Qt.WindowType.Window`, `.show()`) mở qua nút icon Chat trên Deck Browser Pill Bar (`#anki-ai-btn-chat`), menu `Tools -> Anki AI — Box Chat Hỏi Nghĩa & Tạo Thẻ`, hoặc phím tắt `Ctrl+Shift+C`.
   - Khi đóng cửa sổ (`closeEvent`/`reject`), Box Chat dừng worker đang chạy và ẩn (`hide()`) thay vì hủy hội thoại — mở lại vẫn giữ nguyên lịch sử trao đổi.
2. **Định tuyến lệnh Lai (Hybrid Command Routing) trong `MeaningChatPane`**:
   - **Lệnh nhanh `/` (0 độ trễ phân loại)**: `/card <từ|chủ đề>`, `/add ...`, `/tao ...` đi thẳng vào luồng tạo thẻ không tốn lượt Q&A.
   - **Lệnh tự nhiên kết hợp 1 lượt (`<!--anki_action:{...}-->`)**: Khi hỏi nghĩa (`"nghĩa của allocate"`, `"cách dùng từ create a card"`), AI chỉ giải nghĩa Markdown (không bị dương tính giả). Khi ra lệnh trực tiếp (`"tạo thẻ từ này"`, `"tạo 3 thẻ về hợp đồng vào deck TOEIC"`, `"lưu 2 từ vừa hỏi thành thẻ"`), AI gắn tag `<!--anki_action:...-->` (kèm fallback regex mệnh lệnh có chặn câu hỏi) để thực thi tạo 1–20 thẻ.
3. **An toàn Deck, Chống trùng toàn bộ Deck & Hoàn tác (`Undo`)**:
   - `resolve_target_deck_name` khớp tên Deck chính xác hoặc gợi ý gần nhất — tuyệt đối **không tự tạo Deck ma** khi gõ sai tên Deck.
   - `get_all_deck_headwords` quét toàn bộ thẻ trong Deck đích (không bị giới hạn 150 thẻ) để lọc trùng trước khi lưu trên luồng Qt chính (`mw.col.add_note`).
   - Kết quả hiển thị dạng **thẻ biên nhận (`card_receipt`)** tách khỏi lịch sử gửi LLM (tránh làm hỏng luân phiên `user`/`model` của Gemini) kèm nút **`[Hoàn tác]`** (`remove_notes`) và **`[Xem trong Browser]`**. Với lô `> 10` thẻ, yêu cầu xác nhận inline 1 chạm trước khi chạy.
