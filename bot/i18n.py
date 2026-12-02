"""Khmer (default) and English localization strings with Premium Custom Emojis."""

from __future__ import annotations

from typing import Any

from bot.premium_emojis import pe

DEFAULT_LANG = "km"
SUPPORTED_LANGS = ("km", "en")

STRINGS: dict[str, dict[str, str]] = {
    "km": {
        # Startup console errors (plain text for terminal stderr)
        "startup_missing_token": (
            "❌ រកមិនឃើញ BOT_TOKEN ទេ! សូមបើកឯកសារ .env ហើយដាក់ BOT_TOKEN=token_របស់អ្នក រួចដំណើរការម្តងទៀត។"
        ),
        "startup_invalid_token_format": (
            "❌ ទ្រង់ទ្រាយ BOT_TOKEN មិនត្រឹមត្រូវទេ។ Token ពី @BotFather ត្រូវមានទម្រង់ <លេខ>:<អក្សរ>។"
        ),
        "startup_auth_failed": (
            "❌ មិនអាចភ្ជាប់ទៅ Telegram Bot API បានទេ (Token មិនត្រឹមត្រូវ ឬត្រូវបានបិទ)។ សូមពិនិត្យ BOT_TOKEN ក្នុង .env។"
        ),
        "startup_network_failed": (
            "❌ មិនអាចភ្ជាប់បណ្តាញទៅ Telegram Bot API បានទេ ({detail})។ សូមពិនិត្យអ៊ីនធឺណិតរបស់អ្នក។"
        ),
        "startup_no_ffmpeg": (
            "❌ រកមិនឃើញ ffmpeg ឬ ffprobe ទេ!\n"
            "របៀបដំឡើង៖\n"
            "• Windows: winget install Gyan.FFmpeg\n"
            "• macOS: brew install ffmpeg\n"
            "• Ubuntu/Debian: sudo apt update && sudo apt install -y ffmpeg"
        ),
        "startup_no_vp9": (
            "❌ ffmpeg របស់អ្នកមិនគាំទ្រ encoder 'libvpx-vp9' ទេ (ចាំបាច់សម្រាប់ Custom Emoji WEBM)។\n"
            "សូមដំឡើង ffmpeg កំណែពេញលេញ (ឧ. winget install Gyan.FFmpeg ឬ apt install ffmpeg)។"
        ),
        # Main menu & start (Premium Custom Emojis everywhere)
        "welcome": (
            f"{pe('crown')} សួស្តី {{name}}! ស្វាគមន៍មកកាន់ Bot បង្កើត <b>Telegram Custom Emoji Pack</b> {pe('sparkle')}\n\n"
            f"{pe('diamond')} អ្នកអាចផ្ញើ GIF, វីដេអូ, Sticker, ឬរូបភាព មកឱ្យខ្ញុំបំប្លែងជា Custom Emoji (100×100px) ដោយស្វ័យប្រវត្តិ!\n\n"
            f"{pe('fire')} <b>វិធីប្រើរហ័ស៖</b>\n"
            f"{pe('one')} ចុច /newpack ដើម្បីដាក់ឈ្មោះ Pack ថ្មី\n"
            f"{pe('two')} ផ្ញើ GIF / វីដេអូ / រូបភាព (អាចផ្ញើច្រើនក្នុងម្តង)\n"
            f"{pe('three')} ចុច /done ដើម្បីបង្កើត Pack លើ Telegram និងទទួលយក ZIP backup"
        ),
        "help_text": (
            f"{pe('help')} <b>ការណែនាំប្រើប្រាស់</b>\n\n"
            f"{pe('new')} /newpack — បង្កើត Custom Emoji Pack ថ្មី\n"
            f"{pe('check')} /done — បញ្ចប់ការប្រមូល ហើយបង្កើត Pack\n"
            f"{pe('plus')} /addto &lt;short_name&gt; — បន្ថែម Emoji ចូល Pack ដែលមានស្រាប់\n"
            f"{pe('bag')} /mypacks — មើល និងគ្រប់គ្រង Pack របស់អ្នក\n"
            f"{pe('download')} /export &lt;short_name&gt; — ទាញយក ZIP backup (WEBM + manifest.json)\n"
            f"{pe('cancel')} /delete &lt;short_name&gt; — លុប Pack\n"
            f"{pe('edit')} /split 3x3 — កាត់រូប/វីដេអូបន្ទាប់ជាក្រឡា (ឧ. 2x2, 3x3)\n"
            f"{pe('sparkle')} /nobg — កំណត់ការលុបផ្ទៃខាងក្រោយស្វ័យប្រវត្តិ (auto / ai / off)\n"
            f"{pe('tick')} /emojiid — រក Custom Emoji ID ពីសារ ឬ link Pack\n"
            f"{pe('crown')} /setstart — កំណត់សារ និង Emoji Premium លើ /start (Admin)\n"
            f"{pe('cancel')} /cancel — បោះបង់ប្រតិបត្តិការបច្ចុប្បន្ន\n"
            f"{pe('lang')} /lang — ប្តូរភាសា (ខ្មែរ / English)\n\n"
            f"{pe('tip')} <b>ដែនកំណត់ Telegram៖</b>\n"
            "• Video Emoji: WEBM (VP9), 100×100px, ≤3 វិនាទី, ≤30fps, ≤256KB\n"
            "• Static Emoji: WEBP/PNG 100×100px\n"
            "• Animated (.tgs): Bot ប្រើ pass-through ផ្ទាល់ (មិនបំប្លែងពី GIF ទៅ TGS ទេ)\n"
            "• Pack មួយដាក់បានអតិបរមា 200 Emoji"
        ),
        # Button labels (plain text only — icons come from icon_custom_emoji_id!)
        "btn_newpack": "បង្កើត Pack ថ្មី",
        "btn_mypacks": "Pack របស់ខ្ញុំ",
        "btn_help": "ជំនួយ",
        "btn_lang": "ភាសា / Language",
        "btn_done": "បញ្ចប់ & បង្កើត Pack",
        "btn_cancel": "បោះបង់",
        "btn_speedup": "បង្កើនល្បឿន (≤3s)",
        "btn_trim": "កាត់យក 3 វិនាទីដំបូង",
        # Language
        "lang_prompt": f"{pe('lang')} សូមជ្រើសរើសភាសា / Please choose your language:",
        "lang_updated": f"{pe('check')} បានប្តូរភាសាទៅ <b>ភាសាខ្មែរ</b> រួចរាល់!",
        # New pack & collecting
        "ask_pack_title": (
            f"{pe('edit')} សូមបញ្ចូល<b>ឈ្មោះ Pack</b> ថ្មីរបស់អ្នក (ឧ. <code>Funny Khmers</code> ឬ <code>សត្វគួរឱ្យស្រលាញ់</code>)\n"
            "<i>អតិបរមា 64 តួអក្សរ។ ចុច /cancel ដើម្បីបោះបង់។</i>"
        ),
        "invalid_pack_title": f"{pe('warn')} ឈ្មោះ Pack ត្រូវមានចន្លោះពី 1 ដល់ 64 តួអក្សរ។ សូមសាកល្បងម្តងទៀត។",
        "pack_limit_reached": (
            f"{pe('bang')} អ្នកបានបង្កើត Pack ដល់កំណត់អតិបរមា ({{limit}}) ហើយ។ សូមលុប Pack ចាស់ខ្លះជាមុន (/mypacks) ឬប្រើ /addto។"
        ),
        "collecting_started": (
            f"{pe('sparkle')} ចាប់ផ្តើមប្រមូល Emoji សម្រាប់ Pack <b>{{title}}</b>!\n\n"
            "ឥឡូវអ្នកអាចផ្ញើ៖\n"
            "• GIF / Animation\n"
            "• វីដេអូ (MP4, MOV, WEBM, MKV, Video Note)\n"
            "• រូបភាព (PNG, JPG, WEBP)\n"
            "• Sticker (រួមទាំង .tgs)\n\n"
            f"{pe('tip')} <i>ជំនួយ៖</i> អ្នកអាចផ្ញើ /split 3x3 មុនពេលផ្ញើរូប/វីដេអូ ដើម្បីកាត់ជាក្រឡា!\n"
            "ពេលរួចរាល់ សូមចុច /done។"
        ),
        "addto_started": (
            f"{pe('plus')} កំពុងបន្ថែម Emoji ចូល Pack <b>{{title}}</b> (<code>{{short_name}}</code>)\n"
            "បច្ចុប្បន្នមាន {count}/200 Emoji។ សូមផ្ញើ GIF / វីដេអូ / រូបភាព ហើយចុច /done ពេលរួច។"
        ),
        "not_collecting": f"{pe('tip')} អ្នកមិនទាន់បានបើក Pack ណាមួយទេ។ សូមចុច /newpack ដើម្បីចាប់ផ្តើម។",
        "cancelled": f"{pe('cancel')} បានបោះបង់ប្រតិបត្តិការបច្ចុប្បន្ន និងសម្អាតឯកសារបណ្តោះអាសន្នរួចរាល់។",
        "nothing_to_cancel": f"{pe('tip')} មិនមានប្រតិបត្តិការកំពុងដំណើរការទេ។",
        # Media processing
        "processing_media": f"{pe('soon')} កំពុងទាញយក និងបំប្លែងឯកសារ... ({{step}})",
        "step_downloading": "ទាញយកឯកសារ",
        "step_probing": "ពិនិត្យទិន្នន័យវីដេអូ",
        "step_encoding": "បំប្លែងជា Custom Emoji (100×100)",
        "step_splitting": "កាត់ក្រឡា {grid} ({done}/{total})",
        "ask_duration_mode": (
            f"{pe('bolt')} វីដេអូនេះមានរយៈពេល <b>{{duration:.1f}} វិនាទី</b> (លើសពី 3 វិនាទីដែល Telegram កំណត់)។\n"
            "តើអ្នកចង់ដោះស្រាយបែបណា?"
        ),
        "converted_ready": (
            f"{pe('check')} បំប្លែងរួចរាល់! ({{details}})\n"
            f"សូមផ្ញើ <b>Emoji ភ្ជាប់</b> (ឧ. {pe('smile')} ឬ {pe('fire')}) ឬចុចប៊ូតុងខាងក្រោមដើម្បីប្រើ Emoji លំនាំដើម។"
        ),
        "split_ready": (
            f"{pe('check')} កាត់ក្រឡា {{grid}} រួចរាល់ ({{count}} ដុំ)! ទាំងអស់ត្រូវបានបញ្ចូលក្នុងបញ្ជីជាមួយ Emoji {{emoji}}។\n"
            "ផ្ញើឯកសារបន្ថែម ឬចុច /done ដើម្បីបង្កើត Pack។"
        ),
        "tgs_passthrough_notice": (
            f"{pe('diamond')} ឯកសារ <b>.tgs</b> (Lottie vector) មិនអាចបំប្លែងពី GIF បានទេ ប៉ុន្តែ Bot បានទទួល .tgs នេះដោយផ្ទាល់ (pass-through)។\n"
            "សូមផ្ញើ Emoji ភ្ជាប់ ឬចុចប៊ូតុងខាងក្រោម។"
        ),
        "tgs_no_convert_notice": (
            f"{pe('warn')} Bot មិនគាំទ្រការបំប្លែង GIF/Video ទៅជា .tgs (Lottie vector) ទេ។\n"
            "Bot នឹងបំប្លែង GIF/Video ទៅជា Video Custom Emoji (.webm) ដោយស្វ័យប្រវត្តិជំនួសវិញ ឬបើអ្នកមានឯកសារ .tgs ស្រាប់ អ្នកអាចផ្ញើមកផ្ទាល់បាន!"
        ),
        "emoji_assigned": f"{pe('check')} បានភ្ជាប់ Emoji {{emoji}} រួចរាល់! (សរុបក្នុងជួរ៖ {{total}})\nផ្ញើឯកសារបន្ថែម ឬចុច /done។",
        "emoji_default_btn": "ប្រើលំនាំដើម",
        "invalid_emoji": f"{pe('warn')} សូមផ្ញើ Emoji ពិតប្រាកដ (1–5 Emoji) ឬចុចប៊ូតុងខាងក្រោម។",
        "file_too_big_input": f"{pe('warn')} ឯកសារធំពេក ({{size_mb:.1f}} MB)។ Telegram Bot API អនុញ្ញាតទាញយកអតិបរមា {{max_mb}} MB។",
        "rate_limited": f"{pe('warn')} អ្នកផ្ញើលឿនពេក! សូមរង់ចាំបន្តិចមុននឹងផ្ញើម្តងទៀត (កំណត់ {{limit}}/នាទី)។",
        "unsupported_media": (
            f"{pe('warn')} ប្រភេទឯកសារនេះមិនទាន់គាំទ្រទេ។ សូមផ្ញើ GIF, MP4/MOV/WEBM, PNG/JPG/WEBP, ឬ Sticker។"
        ),
        "unknown_message_collecting": (
            f"{pe('tip')} ខ្ញុំកំពុងរង់ចាំ GIF / វីដេអូ / រូបភាព របស់អ្នក។\n"
            "ប្រើ /done ដើម្បីបង្កើត Pack ឬ /cancel ដើម្បីបោះបង់។"
        ),
        "split_usage": f"{pe('warn')} ទម្រង់មិនត្រឹមត្រូវ។ សូមប្រើឧទាហរណ៍៖ <code>/split 3x3</code> ឬ <code>/split 2x2</code> (អតិបរមា 5x5) ឬ <code>/split off</code>។",
        "split_enabled": f"{pe('bolt')} បានបើក Split Mode <b>{{cols}}×{{rows}}</b>! សូមផ្ញើរូបភាព ឬវីដេអូបន្ទាប់ ដើម្បីកាត់ជា {{total}} Emoji។",
        "split_disabled": f"{pe('check')} បានបិទ Split Mode វិញហើយ។",
        "conversion_failed": f"{pe('alert')} ការបំប្លែងឯកសារបរាជ័យ៖ {{reason}}",
        "pack_item_limit": f"{pe('warn')} Pack មួយដាក់បានអតិបរមា 200 Emoji ប៉ុណ្ណោះ។ សូមចុច /done ឥឡូវនេះ។",
        # Done / Pack Creation / Export
        "no_items_collected": f"{pe('warn')} អ្នកមិនទាន់មាន Emoji ណាមួយនៅក្នុងជួរទេ! សូមផ្ញើ GIF, វីដេអូ, ឬរូបភាពជាមុនសិន។",
        "creating_pack": f"{pe('soon')} កំពុងផ្ទុកឡើង និងបង្កើត Pack នៅលើ Telegram ({{done}}/{{total}})...",
        "pack_created_success": (
            f"{pe('party')} <b>បង្កើត Custom Emoji Pack ជោគជ័យ!</b>\n\n"
            f"{pe('sparkle')} ឈ្មោះ៖ <b>{{title}}</b>\n"
            f"{pe('play')} តំណចែករំលែក៖ https://t.me/addemoji/{{short_name}}\n"
            f"{pe('hundred')} ចំនួន៖ {{count}} Emoji\n\n"
            f"{pe('bag')} ខាងក្រោមនេះគឺជា ZIP Backup (ឯកសារ WEBM/WEBP + manifest.json) ដែលអ្នកអាចរក្សាទុក ឬបញ្ជូនបន្ត។"
        ),
        "pack_updated_success": (
            f"{pe('check')} <b>បានបន្ថែម Emoji ចូល Pack ជោគជ័យ!</b>\n\n"
            f"{pe('sparkle')} ឈ្មោះ៖ <b>{{title}}</b>\n"
            f"{pe('play')} តំណ៖ https://t.me/addemoji/{{short_name}}\n"
            f"{pe('plus')} បានបន្ថែម៖ {{added}} | សរុប៖ {{total}} Emoji\n\n"
            f"{pe('tip')} <i>ចំណាំ Telegram Cache៖ បើអ្នកធ្លាប់ដំឡើង Pack នេះរួចហើយ ហើយមិនទាន់ឃើញ Emoji ថ្មីលោតចូលភ្លាម សូមដក Pack នេះចេញពីបញ្ជី Emoji រួចចុច «បើក» ដំឡើងម្តងទៀត ឬបិទ/បើក Telegram។</i>"
        ),
        "pack_add_all_failed": f"{pe('alert')} មិនអាចបន្ថែម Emoji ចូល Pack បានទេ៖\n{{reason}}",
        "pack_partial_warning": f"{pe('warn')} មាន Emoji ចំនួន {{failed}} មិនអាចបន្ថែមបាន៖ {{reason}}",
        "preview_header": "👀 មើលសាកល្បង (Preview)៖\n",
        # My packs / Export / Delete
        "mypacks_empty": f"{pe('bag')} អ្នកមិនទាន់មាន Pack ណាមួយទេ។ ចុច /newpack ដើម្បីបង្កើត!",
        "mypacks_header": f"{pe('bag')} <b>Pack របស់អ្នក ({{count}})៖</b>\nជ្រើសរើស Pack ខាងក្រោមដើម្បីគ្រប់គ្រង៖",
        "pack_not_found": f"{pe('alert')} រកមិនឃើញ Pack <code>{{short_name}}</code> ឬអ្នកមិនមែនជាម្ចាស់ Pack នេះទេ។",
        "export_usage": f"{pe('tip')} សូមបញ្ជាក់ឈ្មោះខ្លីរបស់ Pack ឧទាហរណ៍៖ <code>/export pack_name_by_bot</code>",
        "addto_usage": f"{pe('tip')} សូមបញ្ជាក់ឈ្មោះខ្លីរបស់ Pack ឧទាហរណ៍៖ <code>/addto pack_name_by_bot</code>",
        "delete_usage": f"{pe('tip')} សូមបញ្ជាក់ឈ្មោះខ្លីរបស់ Pack ឧទាហរណ៍៖ <code>/delete pack_name_by_bot</code>",
        "exporting_pack": f"{pe('soon')} កំពុងទាញយកឯកសារ និងបង្កើត ZIP backup...",
        "export_done": f"{pe('download')} នេះជា ZIP Backup សម្រាប់ <b>{{title}}</b> (<code>{{short_name}}</code>)។",
        "delete_confirm": (
            f"{pe('warn')} តើអ្នកប្រាកដថាចង់លុប Pack <b>{{title}}</b> (<code>{{short_name}}</code>) ចោលជាអចិន្ត្រៃយ៍មែនទេ?\n"
            "សកម្មភាពនេះមិនអាចត្រឡប់វិញបានទេ!"
        ),
        "btn_confirm_delete": "បាទ/ចាស លុបចោល",
        "btn_cancel_delete": "បោះបង់",
        "btn_open_pack": "បើក",
        "btn_add_pack": "បន្ថែម",
        "btn_export_pack": "នាំចេញ ZIP",
        "btn_delete_pack": "លុប",
        "pack_deleted": f"{pe('check')} បានលុប Pack <code>{{short_name}}</code> រួចរាល់។",
        # Telegram API error translations
        "tg_err_premium": (
            f"{pe('diamond')} Telegram បានបដិសេធដោយសារត្រូវការ <b>Telegram Premium</b> (សម្រាប់ម្ចាស់ Pack ឬការប្រើ Custom Emoji)។\n"
            "សារដើមពី Telegram: <code>{raw}</code>"
        ),
        "tg_err_occupied": (
            f"{pe('warn')} ឈ្មោះ Pack នេះត្រូវបានប្រើរួចហើយលើ Telegram។ សូមសាកល្បងឈ្មោះផ្សេង ឬ Bot នឹងបង្កើតកន្ទុយថ្មីឱ្យ។"
        ),
        "tg_err_invalid_set": (
            f"{pe('alert')} ឈ្មោះ ឬទម្រង់ Pack មិនត្រឹមត្រូវតាមលក្ខខណ្ឌ Telegram (<code>{{raw}}</code>)។\n"
            "សូមពិនិត្យថាអ្នកបានចុច /start ជាមួយ Bot រួចហើយ។"
        ),
        "tg_err_file_too_big": (
            f"{pe('warn')} ឯកសារធំលើសកំណត់របស់ Telegram (>64KB សម្រាប់ Custom Emoji WEBM/TGS ឬ >256KB សម្រាប់ Sticker)។"
        ),
        "tg_err_too_many": f"{pe('warn')} Pack នេះពេញហើយ (អតិបរមា 200 Emoji)។",
        "tg_err_user_not_started": (
            f"{pe('warn')} Telegram តម្រូវឱ្យម្ចាស់ Pack បានចុច /start ក្នុង Bot នេះជាមុនសិន (PEER_ID_INVALID)។"
        ),
        "tg_err_generic": f"{pe('alert')} កំហុសពី Telegram API៖ <code>{{raw}}</code>",
        # Admin & global errors
        "admin_only": f"{pe('bang')} ពាក្យបញ្ជានេះសម្រាប់តែ Admin ប៉ុណ្ណោះ។",
        "admin_stats": (
            f"{pe('top')} <b>ស្ថិតិប្រព័ន្ធ Bot</b>\n\n"
            f"{pe('crown')} អ្នកប្រើប្រាស់សរុប៖ <b>{{users}}</b>\n"
            f"{pe('bag')} Pack សរុប៖ <b>{{packs}}</b>\n"
            f"{pe('sparkle')} Emoji សរុប៖ <b>{{items}}</b>\n"
            f"{pe('bolt')} ការបំប្លែងសរុប៖ <b>{{conversions}}</b>"
        ),
        "unexpected_error": (
            f"{pe('alert')} មានបញ្ហាបច្ចេកទេសកើតឡើងដោយមិនបានរំពឹងទុក។ សូមព្យាយាមម្តងទៀត ឬចុច /cancel ដើម្បីចាប់ផ្តើមថ្មី។"
        ),
        # Custom emoji inspector & /setstart
        "emojiid_usage": (
            f"{pe('eyes')} <b>របៀបរក Custom Emoji ID</b>\n\n"
            "• ផ្ញើ <b>Emoji Premium</b> ណាមួយមក Bot ដោយផ្ទាល់ ឬ\n"
            "• ផ្ញើ Link Pack (ឧ. <code>https://t.me/addemoji/pack_name</code>) ឬ <code>/emojiid pack_name</code>"
        ),
        "emojiid_found_header": f"{pe('sparkle')} <b>រកឃើញ Custom Emoji ({{count}})៖</b>\n\n",
        "emojiid_pack_header": f"{pe('bag')} <b>Pack: {{title}}</b> (<code>{{short_name}}</code> — {{total}} Emoji)\n\n",
        "emojiid_pack_not_found": (
            f"{pe('alert')} រកមិនឃើញ Pack <code>{{short_name}}</code> លើ Telegram ទេ។\n"
            f"{pe('tip')} សូមប្រើ Link <code>https://t.me/addemoji/...</code> ឬផ្ញើ Emoji Premium ចូល chat នេះដោយផ្ទាល់!"
        ),
        "btn_apply_to_start": "ដាក់ Emoji ទាំងនេះលើ /start",
        "setstart_menu": (
            f"{pe('crown')} <b>កំណត់ Premium Emoji សម្រាប់ /start</b>\n\n"
            "ដោយសារគណនីអ្នកមាន Telegram Premium អ្នកអាចបំពាក់ Emoji ចលនាទាំងក្នុងសារ និងលើប៊ូតុង /start បាន!\n"
            "ស្ថានភាពបច្ចុប្បន្ន៖ <b>{status}</b>"
        ),
        "setstart_status_custom": "កំពុងប្រើសារ/Emoji Premium ផ្ទាល់ខ្លួន",
        "setstart_status_default": "លំនាំដើម (Emoji Premium ស្រាប់)",
        "btn_setstart_custom": "សរសេរសារ /start ជាមួយ Emoji Premium",
        "btn_setstart_forum": "ប្រើ Emoji ផ្លូវការរបស់ Telegram",
        "btn_setstart_reset": "ត្រឡប់ទៅលំនាំដើម",
        "setstart_ask_content": (
            f"{pe('edit')} សូមផ្ញើ <b>សារស្វាគមន៍ថ្មី</b> ដែលមាន Emoji Premium នៅក្នុងនោះមកឥឡូវនេះ!\n"
            f"{pe('tip')} អ្នកអាចដាក់ <code>{{name}}</code> ដើម្បីបង្ហាញឈ្មោះអ្នកប្រើប្រាស់។ ចុច /cancel ដើម្បីបោះបង់។"
        ),
        "setstart_saved": f"{pe('check')} បានរក្សាទុកសារ និងប៊ូតុង Premium សម្រាប់ /start រួចរាល់! សាកល្បងចុច /start ដើម្បីមើលលទ្ធផល។",
        "setstart_reset_done": f"{pe('tick')} បានត្រឡប់ /start ទៅទម្រង់លំនាំដើមវិញហើយ។",
        "setstart_no_last": f"{pe('tip')} មិនទាន់មាន Emoji Premium ដែលបានរកឃើញទេ។ សូមផ្ញើ Emoji Premium ឬ link Pack មកជាមុនសិន។",
        # Background removal
        "bg_cleaned_tag": "បានកាត់ផ្ទៃខាងក្រោយថ្លា",
        "btn_rmbg_ai": "លុបផ្ទៃ AI (គ្រប់ផ្ទៃ)",
        "btn_rmbg_edge": "លុបផ្ទៃជុំវិញ",
        "btn_keep_bg": "រក្សាផ្ទៃដើម",
        "nobg_usage": (
            f"{pe('sparkle')} <b>ការកំណត់លុប Background ស្វ័យប្រវត្តិ</b>\n"
            "បច្ចុប្បន្ន៖ <b>{mode}</b>\n\n"
            "• <code>/nobg auto</code> — លុបផ្ទៃខ្មៅ/ស/ពណ៌ជុំវិញដោយស្វ័យប្រវត្តិ (ណែនាំ)\n"
            "• <code>/nobg ai</code> — ប្រើ AI កាត់ផ្ទៃខាងក្រោយគ្រប់ប្រភេទ\n"
            "• <code>/nobg off</code> — បិទការលុបផ្ទៃ"
        ),
        "nobg_updated": f"{pe('check')} បានប្តូររបៀបលុបផ្ទៃខាងក្រោយទៅ <b>{{mode}}</b> រួចរាល់!",
        "ai_bg_unavailable": f"{pe('warn')} មុខងារ AI លុបផ្ទៃ (rembg) មិនទាន់រួចរាល់លើម៉ាស៊ីននេះទេ។ សូមប្រើលុបផ្ទៃជុំវិញជំនួស។",
    },
    "en": {
        "startup_missing_token": (
            "❌ BOT_TOKEN is missing! Please add BOT_TOKEN=your_token to .env and restart."
        ),
        "startup_invalid_token_format": (
            "❌ Invalid BOT_TOKEN format. A token from @BotFather must look like <digits>:<characters>."
        ),
        "startup_auth_failed": (
            "❌ Failed to authenticate with Telegram Bot API (invalid or revoked token). Check BOT_TOKEN in .env."
        ),
        "startup_network_failed": (
            "❌ Could not reach Telegram Bot API ({detail}). Please check your network connection."
        ),
        "startup_no_ffmpeg": (
            "❌ ffmpeg or ffprobe was not found!\n"
            "Install instructions:\n"
            "• Windows: winget install Gyan.FFmpeg\n"
            "• macOS: brew install ffmpeg\n"
            "• Ubuntu/Debian: sudo apt update && sudo apt install -y ffmpeg"
        ),
        "startup_no_vp9": (
            "❌ Your ffmpeg build lacks the 'libvpx-vp9' encoder (required for video custom emojis).\n"
            "Please install a full ffmpeg build."
        ),
        "welcome": (
            f"{pe('crown')} Hello {{name}}! Welcome to the <b>Telegram Custom Emoji Pack</b> Bot {pe('sparkle')}\n\n"
            f"{pe('diamond')} Send me GIFs, videos, stickers, or images and I will convert them into 100×100px Custom Emojis!\n\n"
            f"{pe('fire')} <b>Quick Start:</b>\n"
            f"{pe('one')} Send /newpack to name your new pack\n"
            f"{pe('two')} Send GIFs / videos / images (albums supported)\n"
            f"{pe('three')} Send /done to publish on Telegram and get a ZIP backup"
        ),
        "help_text": (
            f"{pe('help')} <b>Help & Commands</b>\n\n"
            f"{pe('new')} /newpack — Create a new Custom Emoji Pack\n"
            f"{pe('check')} /done — Finish collecting and create/update the pack\n"
            f"{pe('plus')} /addto &lt;short_name&gt; — Add more emojis to an existing pack\n"
            f"{pe('bag')} /mypacks — View and manage your packs\n"
            f"{pe('download')} /export &lt;short_name&gt; — Download ZIP backup (WEBM + manifest.json)\n"
            f"{pe('cancel')} /delete &lt;short_name&gt; — Delete a pack\n"
            f"{pe('edit')} /split 3x3 — Split the next image/video into a grid (e.g. 2x2, 3x3)\n"
            f"{pe('sparkle')} /nobg — Auto background removal mode (auto / ai / off)\n"
            f"{pe('tick')} /emojiid — Inspect Custom Emoji IDs from messages or pack links\n"
            f"{pe('crown')} /setstart — Customize /start Premium Emojis (Admin)\n"
            f"{pe('cancel')} /cancel — Cancel the current operation\n"
            f"{pe('lang')} /lang — Switch language (Khmer / English)\n\n"
            f"{pe('tip')} <b>Telegram Specs:</b>\n"
            "• Video Emoji: WEBM (VP9), 100×100px, ≤3s, ≤30fps, ≤256KB\n"
            "• Static Emoji: WEBP/PNG 100×100px\n"
            "• Animated (.tgs): Passed through directly (GIF-to-TGS is not supported)\n"
            "• Max 200 emojis per pack"
        ),
        "btn_newpack": "New Pack",
        "btn_mypacks": "My Packs",
        "btn_help": "Help",
        "btn_lang": "Language",
        "btn_done": "Done & Create Pack",
        "btn_cancel": "Cancel",
        "btn_speedup": "Speed up (≤3s)",
        "btn_trim": "Trim first 3s",
        "lang_prompt": f"{pe('lang')} Please choose your language:",
        "lang_updated": f"{pe('check')} Language switched to <b>English</b>!",
        "ask_pack_title": (
            f"{pe('edit')} Enter a <b>title</b> for your new Custom Emoji Pack (1–64 chars).\n"
            "<i>Send /cancel to abort.</i>"
        ),
        "invalid_pack_title": f"{pe('warn')} Pack title must be between 1 and 64 characters. Please try again.",
        "pack_limit_reached": (
            f"{pe('bang')} You have reached the maximum pack limit ({{limit}}). Delete an old pack (/mypacks) or use /addto."
        ),
        "collecting_started": (
            f"{pe('sparkle')} Collecting emojis for pack <b>{{title}}</b>!\n\n"
            "Send GIFs, videos, images, or stickers (.tgs pass-through supported).\n"
            f"{pe('tip')} Tip: send <code>/split 3x3</code> before an image/video to slice it into grid tiles!\n"
            "Send /done when finished."
        ),
        "addto_started": (
            f"{pe('plus')} Adding emojis to <b>{{title}}</b> (<code>{{short_name}}</code>)\n"
            "Currently {count}/200 emojis. Send media and press /done when ready."
        ),
        "not_collecting": f"{pe('tip')} You don't have an active pack session. Use /newpack to start.",
        "cancelled": f"{pe('cancel')} Current operation cancelled and temporary files cleaned up.",
        "nothing_to_cancel": f"{pe('tip')} Nothing is currently in progress.",
        "processing_media": f"{pe('soon')} Processing media... ({{step}})",
        "step_downloading": "Downloading file",
        "step_probing": "Inspecting media stream",
        "step_encoding": "Encoding Custom Emoji (100×100)",
        "step_splitting": "Splitting grid {grid} ({done}/{total})",
        "ask_duration_mode": (
            f"{pe('bolt')} This video is <b>{{duration:.1f}}s</b> long (Telegram limit is 3s).\n"
            "How would you like to process it?"
        ),
        "converted_ready": (
            f"{pe('check')} Converted! ({{details}})\n"
            "Reply with the <b>associated emoji</b>, or tap the button below for default."
        ),
        "split_ready": (
            f"{pe('check')} Grid {{grid}} split complete ({{count}} tiles)! Added with emoji {{emoji}}.\n"
            "Send more media or tap /done."
        ),
        "tgs_passthrough_notice": (
            f"{pe('diamond')} <b>.tgs</b> vector stickers are passed through directly without conversion.\n"
            "Reply with an associated emoji or tap the button below."
        ),
        "tgs_no_convert_notice": (
            f"{pe('warn')} Converting GIF/Video to .tgs is not supported; it will be encoded as a Video Custom Emoji (.webm). "
            "If you already have a .tgs file, send it directly for pass-through!"
        ),
        "emoji_assigned": f"{pe('check')} Assigned emoji {{emoji}}! (Queued items: {{total}})\nSend more media or /done.",
        "emoji_default_btn": "Use Default",
        "invalid_emoji": f"{pe('warn')} Please send 1–5 valid emoji characters or tap the button below.",
        "file_too_big_input": f"{pe('warn')} File too large ({{size_mb:.1f}} MB). Bot API limit is {{max_mb}} MB.",
        "rate_limited": f"{pe('warn')} You are sending too fast! Please wait a moment ({{limit}}/min limit).",
        "unsupported_media": f"{pe('warn')} Unsupported media type. Send GIF, MP4/MOV/WEBM, PNG/JPG/WEBP, or a sticker.",
        "unknown_message_collecting": (
            f"{pe('tip')} Waiting for your GIF / video / image.\n"
            "Use /done to build the pack or /cancel to abort."
        ),
        "split_usage": f"{pe('warn')} Usage: <code>/split 3x3</code>, <code>/split 2x2</code> (max 5x5), or <code>/split off</code>.",
        "split_enabled": f"{pe('bolt')} Split Mode enabled: <b>{{cols}}×{{rows}}</b> ({{total}} tiles) for the next image/video.",
        "split_disabled": f"{pe('check')} Split Mode disabled.",
        "conversion_failed": f"{pe('alert')} Conversion failed: {{reason}}",
        "pack_item_limit": f"{pe('warn')} A pack can hold at most 200 emojis. Please send /done now.",
        "no_items_collected": f"{pe('warn')} No emojis queued yet! Send a GIF, video, or image first.",
        "creating_pack": f"{pe('soon')} Uploading and creating pack on Telegram ({{done}}/{{total}})...",
        "pack_created_success": (
            f"{pe('party')} <b>Custom Emoji Pack Created!</b>\n\n"
            f"{pe('sparkle')} Title: <b>{{title}}</b>\n"
            f"{pe('play')} Share link: https://t.me/addemoji/{{short_name}}\n"
            f"{pe('hundred')} Count: {{count}} emojis\n\n"
            f"{pe('bag')} Attached is your ZIP backup (WEBM/WEBP files + manifest.json)."
        ),
        "pack_updated_success": (
            f"{pe('check')} <b>Emojis Added to Pack!</b>\n\n"
            f"{pe('sparkle')} Title: <b>{{title}}</b>\n"
            f"{pe('play')} Link: https://t.me/addemoji/{{short_name}}\n"
            f"{pe('plus')} Added: {{added}} | Total: {{total}} emojis\n\n"
            f"{pe('tip')} <i>Telegram Cache Note: If you already installed this pack and don't see new emojis right away, remove & re-add the pack or restart Telegram.</i>"
        ),
        "pack_add_all_failed": f"{pe('alert')} Could not add emojis to the pack:\n{{reason}}",
        "pack_partial_warning": f"{pe('warn')} {{failed}} item(s) could not be added: {{reason}}",
        "preview_header": "👀 Preview:\n",
        "mypacks_empty": f"{pe('bag')} You don't have any packs yet. Tap /newpack to create one!",
        "mypacks_header": f"{pe('bag')} <b>Your Packs ({{count}}):</b>\nSelect a pack to manage:",
        "pack_not_found": f"{pe('alert')} Pack <code>{{short_name}}</code> was not found or you are not its owner.",
        "export_usage": f"{pe('tip')} Usage: <code>/export pack_short_name</code>",
        "addto_usage": f"{pe('tip')} Usage: <code>/addto pack_short_name</code>",
        "delete_usage": f"{pe('tip')} Usage: <code>/delete pack_short_name</code>",
        "exporting_pack": f"{pe('soon')} Downloading files and creating ZIP backup...",
        "export_done": f"{pe('download')} ZIP Backup for <b>{{title}}</b> (<code>{{short_name}}</code>).",
        "delete_confirm": (
            f"{pe('warn')} Permanently delete pack <b>{{title}}</b> (<code>{{short_name}}</code>)?\n"
            "This cannot be undone!"
        ),
        "btn_confirm_delete": "Yes, Delete",
        "btn_cancel_delete": "Cancel",
        "btn_open_pack": "Open",
        "btn_add_pack": "Add",
        "btn_export_pack": "Export ZIP",
        "btn_delete_pack": "Delete",
        "pack_deleted": f"{pe('check')} Pack <code>{{short_name}}</code> has been deleted.",
        "tg_err_premium": (
            f"{pe('diamond')} Telegram rejected the request because <b>Telegram Premium</b> is required.\n"
            "Details: <code>{raw}</code>"
        ),
        "tg_err_occupied": f"{pe('warn')} That pack short name is already taken on Telegram.",
        "tg_err_invalid_set": (
            f"{pe('alert')} Invalid pack name or set parameters (<code>{{raw}}</code>). Make sure the owner has started this bot."
        ),
        "tg_err_file_too_big": (
            f"{pe('warn')} Sticker file exceeds Telegram's size limits (>64KB for Custom Emoji WEBM/TGS, >256KB for video stickers)."
        ),
        "tg_err_too_many": f"{pe('warn')} This pack has reached Telegram's 200-emoji limit.",
        "tg_err_user_not_started": f"{pe('warn')} Pack owner must start the bot first (PEER_ID_INVALID).",
        "tg_err_generic": f"{pe('alert')} Telegram API error: <code>{{raw}}</code>",
        "admin_only": f"{pe('bang')} This command is restricted to administrators.",
        "admin_stats": (
            f"{pe('top')} <b>Bot System Stats</b>\n\n"
            f"{pe('crown')} Users: <b>{{users}}</b>\n"
            f"{pe('bag')} Packs: <b>{{packs}}</b>\n"
            f"{pe('sparkle')} Emojis: <b>{{items}}</b>\n"
            f"{pe('bolt')} Conversions: <b>{{conversions}}</b>"
        ),
        "unexpected_error": f"{pe('alert')} An unexpected error occurred. Please try again or send /cancel.",
        "emojiid_usage": (
            f"{pe('eyes')} <b>How to get Custom Emoji IDs</b>\n\n"
            "• Send any <b>Premium Emoji</b> directly to this chat, or\n"
            "• Send a pack link (e.g. <code>https://t.me/addemoji/pack_name</code>) or <code>/emojiid pack_name</code>."
        ),
        "emojiid_found_header": f"{pe('sparkle')} <b>Found Custom Emojis ({{count}}):</b>\n\n",
        "emojiid_pack_header": f"{pe('bag')} <b>Pack: {{title}}</b> (<code>{{short_name}}</code> — {{total}} emojis)\n\n",
        "emojiid_pack_not_found": (
            f"{pe('alert')} Pack <code>{{short_name}}</code> was not found on Telegram.\n"
            f"{pe('tip')} Paste the exact <code>https://t.me/addemoji/...</code> link or send the Premium Emoji directly in chat!"
        ),
        "btn_apply_to_start": "Use these on /start",
        "setstart_menu": (
            f"{pe('crown')} <b>Customize /start with Premium Emojis</b>\n\n"
            "Because your bot owner account has Telegram Premium, /start messages and buttons can display custom emojis!\n"
            "Current status: <b>{status}</b>"
        ),
        "setstart_status_custom": "Custom Premium /start active",
        "setstart_status_default": "Default (built-in Premium emojis)",
        "btn_setstart_custom": "Send custom /start message",
        "btn_setstart_forum": "Use Telegram official animated emojis",
        "btn_setstart_reset": "Reset to default",
        "setstart_ask_content": (
            f"{pe('edit')} Send your new <b>/start welcome message</b> containing any Premium Emojis!\n"
            f"{pe('tip')} Use <code>{{name}}</code> for the user's name. Send /cancel to abort."
        ),
        "setstart_saved": f"{pe('check')} Saved custom Premium /start message & button icons! Send /start to preview.",
        "setstart_reset_done": f"{pe('tick')} Reset /start back to default.",
        "setstart_no_last": f"{pe('tip')} No inspected custom emojis found yet. Send a Premium Emoji or pack link first.",
        "bg_cleaned_tag": "BG cleaned",
        "btn_rmbg_ai": "AI Remove BG",
        "btn_rmbg_edge": "Clean Edge BG",
        "btn_keep_bg": "Keep Original BG",
        "nobg_usage": (
            f"{pe('sparkle')} <b>Background Removal Mode</b>\n"
            "Current: <b>{mode}</b>\n\n"
            "• <code>/nobg auto</code> — Auto-remove solid/black/white outer borders (recommended)\n"
            "• <code>/nobg ai</code> — Always use AI background removal\n"
            "• <code>/nobg off</code> — Keep original background"
        ),
        "nobg_updated": f"{pe('check')} Background removal mode set to <b>{{mode}}</b>!",
        "ai_bg_unavailable": f"{pe('warn')} AI background removal (rembg) is unavailable in this environment.",
    },
}


def t(key: str, lang: str = DEFAULT_LANG, **kwargs: Any) -> str:
    """Translate a message key into the requested language with safe fallback."""
    table = STRINGS.get(lang, STRINGS[DEFAULT_LANG])
    template = table.get(key) or STRINGS[DEFAULT_LANG].get(key, key)
    if kwargs:
        return template.format(**kwargs)
    return template
