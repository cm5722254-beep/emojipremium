# 🎨 Telegram Custom Emoji Pack Bot (ខ្មែរ / English)

Bot Telegram សម្រាប់បំប្លែង **GIF / វីដេអូ / រូបភាព / Sticker** ទៅជា **Telegram Custom Emoji Pack** (Emoji ពិសេស 100×100px) ដោយស្វ័យប្រវត្តិ រួមជាមួយតំណចែករំលែក (`https://t.me/addemoji/...`) និងឯកសារ **ZIP Backup** (`emojis/*` + `manifest.json`)។

---

## ✨ មុខងារសំខាន់ៗ

- **Plug-and-Play**: ដាក់តែ `BOT_TOKEN` ក្នុង `.env` រួចដំណើរការភ្លាម (បង្កើត SQLite DB និងថតទិន្នន័យដោយស្វ័យប្រវត្តិ)
- **បំប្លែងតាមស្តង់ដារ Telegram យ៉ាងតឹងរឹង**:
  - Video Custom Emoji: `.webm` (VP9), គ្មានសំឡេង, `100×100px`, `≤ 3 វិនាទី`, `≤ 30 fps`, `≤ 256 KB`, loop បាន
  - បើវីដេអូ/GIF វែងជាង 3 វិនាទី៖ បង្កើនល្បឿនឱ្យនៅក្រោម 3s ដោយស្វ័យប្រវត្តិ (ឬជ្រើសប៊ូតុង **✂️ កាត់ 3s ដំបូង**)
  - បន្ថយ CRF (30 → 34 → 38 → 42 → 48 → 54) និង FPS (24 → 20 → 15) ដោយស្វ័យប្រវត្តិដើម្បីឱ្យទំហំ `≤ 256 KB`
  - រូបភាពធម្មតា (PNG/JPG/WEBP): បំប្លែងជា `.webp` ថ្លា `100×100px`
  - `.tgs` Sticker (Lottie vector): ប្រើ pass-through ផ្ទាល់ដោយមិនបាត់បង់គុណភាព
- **Split Mode (`/split 3x3`)**: កាត់រូបភាព ឬវីដេអូធំ ទៅជាក្រឡា Emoji ច្រើនដុំក្នុងម្តង (ឧ. `2x2`, `3x3`, `4x4`)
- **Album / Media Group**: ផ្ញើរូបភាព ឬវីដេអូច្រើនក្នុងពេលតែមួយ
- **គ្រប់គ្រង Pack ពេញលេញ**: `/newpack`, `/done`, `/addto`, `/mypacks`, `/export`, `/delete`, `/cancel`, `/lang` (ខ្មែរ / English)

---

## 🚀 របៀបដំឡើង និងដំណើរការ (ជំហានងាយៗសម្រាប់អ្នកទូទៅ)

### ជំហានទី 1៖ បង្កើត Bot ជាមួយ @BotFather ដើម្បីយក Token
1. បើកកម្មវិធី Telegram ហើយស្វែងរក **@BotFather** (មានសញ្ញាធីកពណ៌ខៀវ)
2. ចុច **Start** រួចផ្ញើពាក្យបញ្ជា `/newbot`
3. ដាក់ឈ្មោះ Bot (ឧ. `My Emoji Maker`) និង Username ដែលបញ្ចប់ដោយ `bot` (ឧ. `my_emoji_maker_bot`)
4. @BotFather នឹងផ្ញើ **HTTP API Token** មកឱ្យអ្នក (ឧទាហរណ៍៖ `123456789:ABCdef...`) — សូមចម្លង Token នេះទុក។

### ជំហានទី 2៖ កំណត់ឯកសារ `.env`
1. ចម្លងឯកសារ `.env.example` ទៅជាឈ្មោះ `.env`៖
   - **Windows (PowerShell)**: `copy .env.example .env`
   - **Mac / Linux**: `cp .env.example .env`
2. បើកឯកសារ `.env` ដោយ Notepad ឬ Editor ណាមួយ ហើយដាក់ Token របស់អ្នក៖
   ```env
   BOT_TOKEN=123456789:ABCdefGHIjklMNOpqrsTUVwxyz
   ```
   *(ការកំណត់ផ្សេងៗដូចជា `MAX_FILE_MB=20`, `MAX_PACKS_PER_USER=5`, `DATA_DIR=./data` មានតម្លៃលំនាំដើមរួចហើយ មិនចាំបាច់ប្តូរទេ)*

### ជំហានទី 3៖ ដំឡើង FFmpeg (ត្រូវការជាចាំបាច់សម្រាប់បំប្លែងវីដេអូ/GIF)
- **Windows**: បើក Terminal / PowerShell រួចវាយ៖
  ```powershell
  winget install Gyan.FFmpeg
  ```
  *(ក្រោយដំឡើងរួច សូមបិទ Terminal ហើយបើកម្តងទៀត)*
- **macOS**:
  ```bash
  brew install ffmpeg
  ```
- **Ubuntu / Debian Linux**:
  ```bash
  sudo apt update && sudo apt install -y ffmpeg
  ```

### ជំហានទី 4៖ ដំណើរការ Bot
#### វិធី ក៖ ដំណើរការផ្ទាល់ដោយ Python (ត្រូវការ Python 3.11+)
```bash
pip install -r requirements.txt
python -m bot
```

#### វិធី ខ៖ ដំណើរការដោយ Docker (មិនចាំបាច់ដំឡើង Python/FFmpeg លើម៉ាស៊ីន)
```bash
docker compose up -d
```
ដើម្បីមើល Log៖
```bash
docker compose logs -f
```

ពេលដំណើរការជោគជ័យ អ្នកនឹងឃើញសារក្នុង Console៖
`✅ Bot @username_របស់អ្នក ready`

### ជំហានទី 5៖ ចាប់ផ្តើមប្រើលើ Telegram
1. បើក Telegram ហើយចូលទៅកាន់ Bot របស់អ្នក
2. ចុច **Start** (`/start`)
3. ចុច **✨ បង្កើត Pack ថ្មី** ឬវាយ `/newpack` → ដាក់ឈ្មោះ Pack
4. ផ្ញើ GIF, វីដេអូ, ឬរូបភាព (អាចសាកល្បង `/split 3x3` មុនផ្ញើរូបភាព!)
5. វាយ `/done` ដើម្បីបង្កើត Pack ពិត និងទាញយក ZIP Backup!

---

## 📋 តារាងពាក្យបញ្ជា

| ពាក្យបញ្ជា | មុខងារ |
|---|---|
| `/start` | ចាប់ផ្តើមប្រើប្រាស់ និងបើកម៉ឺនុយមេ |
| `/newpack` | បង្កើត Custom Emoji Pack ថ្មី |
| `/done` | បញ្ចប់ការប្រមូល ហើយបង្កើត/បន្ថែមចូល Pack |
| `/addto <short_name>` | បន្ថែម Emoji ចូល Pack ដែលមានស្រាប់ |
| `/mypacks` | មើលបញ្ជី Pack និងគ្រប់គ្រង (បើក / បន្ថែម / Export / លុប) |
| `/export <short_name>` | ទាញយក ZIP Backup (WEBM/WEBP + `manifest.json`) |
| `/delete <short_name>` | លុប Pack (មានការបញ្ជាក់ជាមុន) |
| `/split 3x3` | កាត់រូបភាព/វីដេអូបន្ទាប់ជាក្រឡា (`2x2` ដល់ `5x5`) ឬ `/split off` |
| `/cancel` | បោះបង់ប្រតិបត្តិការបច្ចុប្បន្ន |
| `/lang` | ប្តូរភាសា (ភាសាខ្មែរ / English) |
| `/stats` | មើលស្ថិតិប្រព័ន្ធ (សម្រាប់ Admin ក្នុង `ADMIN_IDS`) |

---

## 🔧 ដោះស្រាយបញ្ហា (Troubleshooting)

1. **សារកំហុស៖ រកមិនឃើញ `ffmpeg` ឬ `libvpx-vp9`**
   - ពិនិត្យដោយវាយ `ffmpeg -version` និង `ffmpeg -encoders | findstr libvpx-vp9` (Windows) ឬ `grep libvpx-vp9` (Mac/Linux)។
   - បើគ្មាន សូមដំឡើងកំណែពេញលេញតាមជំហានទី 3 ឬកំណត់ផ្លូវពេញនៅក្នុង `.env`៖
     `FFMPEG_PATH=C:\path\to\ffmpeg.exe`
     `FFPROBE_PATH=C:\path\to\ffprobe.exe`

2. **សារកំហុស៖ `BOT_TOKEN` ខុស ឬ មិនអាចភ្ជាប់ Telegram API**
   - ពិនិត្យ `.env` ថាមិនមានដកឃ្លា ឬសញ្ញា `"..."` លើសជុំវិញ Token ទេ។
   - ប្រាកដថាអ្នកបានចម្លង Token ពេញលេញពី @BotFather (បើមិនប្រាកដ សូមចូល @BotFather → `/revoke` ដើម្បីយក Token ថ្មី)។

3. **Telegram បង្ហាញកំហុសទាក់ទងនឹង Telegram Premium**
   - ការប្រើប្រាស់ ឬបង្កើត Custom Emoji Pack មួយចំនួនលើ Telegram អាចតម្រូវឱ្យម្ចាស់ Pack មាន **Telegram Premium** (ឬ Bot ត្រូវការសិទ្ធិសម្រាប់ផ្ញើ Custom Emoji ក្នុងសារ Preview)។ Bot នឹងបង្ហាញសារកំហុសពិតប្រាកដពី Telegram ដើម្បីឱ្យអ្នកដឹងច្បាស់។

4. **ឈ្មោះ Pack ស្ទួន (`STICKERSET_NAME_OCCUPIED`)**
   - Bot នឹងបន្ថែមអក្សរចៃដន្យ 4 តួនៅចុងឈ្មោះ (មុន `_by_bot`) ដោយស្វ័យប្រវត្តិ។ អ្នកក៏អាចប្រើឈ្មោះ Pack ថ្មីផ្សេងទៀតបានដែរ។

5. **វីដេអូ ឬ GIF មិនអាចបំប្លែងបាន ឬធំពេក**
   - Telegram Bot API អនុញ្ញាតឱ្យ Bot ទាញយកឯកសារទំហំអតិបរមា **20 MB**។ សូមកាត់បន្ថយទំហំឯកសារមុនផ្ញើ បើលើសពី 20 MB។
