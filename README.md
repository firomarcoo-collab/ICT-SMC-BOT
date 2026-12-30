# ICT-SMC-BOT

الملفات:

- `ICT_SMC_AutoTrader.mq5`: البوت الأصلي لمنصة MetaTrader 5 (يعمل على ويندوز فقط).
  **تحذير:** هذا الملف خبير (EA) قديم **يحتوي أوامر تداول آلي** (`CTrade.BuyLimit/SellLimit`). هو **ليس جزءاً** من تشغيل Python ولا من تطبيق APK، وهو غير معدَّل. لا تشغّله على حساب حقيقي. سياسة المشروع الحالية: **تنبيهات فقط (Alerts Only)** ولا تنفيذ آلي.
- `ict_alerts.py`: **وضع التنبيهات المجاني** على أندرويد (Termux). يراقب البتكوين والذهب وناسداك وداوجونز ويرسل لك الإشارة، وتضع الأمر يدوياً في MT5.
- `ict_smc_bot.py`: منطق الإشارات، ومعه نسخة تنفيذ آلي تعمل عبر MetaApi (خدمة **مدفوعة**).
- `classic.py`: التأكيدات الكلاسيكية (اتجاه EMA، فيبوناتشي، مستويات القمم والقيعان، شموع الابتلاع والانعكاس) وإشارة كلاسيكية مستقلة.
- `extras.py`: حاسبة اللوت، جلسات لندن ونيويورك، وتنبيهات الأخبار القوية.
- `markets.py` و`markets.json`: مواصفات كل سوق من وسيطك (يُملأ يدوياً)، ولا يُخمَّن شيء منها. افحص الحالة بـ`python markets.py`.
- `data_layer.py`: طبقة البيانات: فحص جودة الشموع (مفقودة، شاذة، مكررة، OHLC مستحيل، توقيت مستقبلي، قديمة)، وبصمة البيانات خلف كل إشارة، ومزوّد البيانات المجاني. مزوّد MT5 غير مكتوب لأنه يحتاج Windows.
- `structure.py`: محرك البنية والسيولة (BOS وCHoCH وMSS وPDH/PDL وPWH/PWL وآسيا وEqual H/L وسحب السيولة وPremium/Discount وOTE وفيبوناتشي وFVG وOB وBreaker وInducement) على شموع مغلقة فقط، وتعريفات كل مفهوم مكتوبة في أول الملف.
- `PLAN.md`: خطة التطوير إلى المحرك الاحترافي ومراحله وقيوده.
- `stats.py`: ملخص كل الصفقات المنتهية من `results.csv`.
- `tracker.py`: يتابع كل إشارة ويبلغك ربحت أم خسرت.
- `rct.py`: استراتيجية RCT (ارتداد واستمرار الاتجاه).
- `events.py`: تنبيهات مبكرة: سحب السيولة وFVG وOrder Block.
- `alert.wav`: نغمة التنبيه.
- `backtest.py`: يعيد تشغيل الإشارات على شموع سابقة ويحسب النتائج.
- `test_logic.py` و`test_rct.py` و`test_us_open.py` و`test_tracker.py` و`test_markets.py` و`test_structure.py` و`test_data_layer.py` و`test_events.py` و`test_extras.py` و`test_classic.py` و`test_alerts.py` و`test_backtest.py`: اختبارات تعمل بدون إنترنت.

## وضع التنبيهات على أندرويد (مجاني)

لا يحتاج أي تثبيت إضافي سوى Python.

```
pkg update && pkg install python git
git clone https://github.com/firomarcoo-collab/ICT-SMC-BOT
cd ICT-SMC-BOT
termux-wake-lock
python ict_alerts.py
```

لتحديث الملفات لاحقاً: `cd ICT-SMC-BOT` ثم `git pull`.

يطبع البوت سطراً لكل رمز كل 5 دقائق، مثل `BTCUSD: price 98000.00 ok`. وعند ظهور إشارة يطبع:

```
ICT SMC ALERT: BUY LIMIT BTCUSD
Entry / SL / TP / Risk distance
```

وتضع أنت أمر Buy Limit أو Sell Limit بهذه القيم في تطبيق MT5.

### اختيار الرموز

```
SYMBOLS=BTCUSD,XAUUSD python ict_alerts.py
```

الرموز المتاحة: `BTCUSD` و`XAUUSD` و`US100` (ناسداك) و`US30` (داوجونز) و`EURUSD` (يورو دولار، من Yahoo).

### مصادر الأسعار

- البتكوين: Binance (سعر فوري).
- الذهب: Yahoo Finance سعر فوري `XAUUSD=X`. ناسداك وداوجونز: مؤشرات `^NDX` و`^DJI` (أسعار فورية وليست عقوداً). وللعقود الآجلة: `FUTURES=1` (الكل) أو `FUTURES=US100,US30` (المؤشرات فقط، لأن المؤشرات الفورية لا تتحرك إلا في ساعات السوق الأمريكي، أما العقود فتتداول تقريباً 24 ساعة؛ السعر يختلف عن CFD لديك بفارق يحتاج `OFFSET_US100` وغيره).
- إذا ظهرت الرسالة `data delayed` والسوق مفتوح، فالمصدر متأخر عن السوق، فجرّب `FUTURES=1`.

هذه الأسعار قد تختلف عن أسعار وسيطك (JustMarkets لا يوفر مصدراً مجانياً يقرأه البوت). ولتقريب المستويات من وسيطك استخدم **الإزاحة**:

1. شغّل البوت بدون إزاحة، وانظر السعر الذي يطبعه لكل رمز، مثل `XAUUSD: price 4012.30 ok`.
2. قارنه بالسعر الحالي لنفس الرمز في MT5، وفرق السعر هو الإزاحة. مثال: MT5 يعرض 4000.10 والبوت 4012.30، فالإزاحة هي `-12.2`.
3. أعد التشغيل وفق الصيغة:
   ```
   OFFSET_XAUUSD=-12.2 OFFSET_US100=35 python ict_alerts.py
   ```
   فتخرج الأرقام الجديدة بأسعار وسيطك.

الفرق يتغير ببطء مع الوقت (وعند تبديل العقد الآجل)، فأعد حسابه كل بضعة أيام. وقبل وضع أي أمر قارن "Price now" بسعر MT5 للتأكد.

### الأسواق المغلقة

الذهب والمؤشرات مغلقة في عطلة نهاية الأسبوع، وسيطبع البوت `market closed or data delayed` لها. أما البتكوين فيعمل طوال الأسبوع، وهو مناسب للتجربة في أي وقت.

### تنبيه على الهاتف (اختياري)

- **إشعارات Termux:** ثبّت تطبيق Termux:API من F-Droid ثم `pkg install termux-api`. بعدها يرسل البوت إشعاراً بصوت عند كل إشارة.
- **نغمة خاصة:** الملف `alert.wav` (نغمة صاعدة قصيرة) يُشغَّل مع كل إشارة تلقائياً. لاستخدام نغمتك: `ALERT_SOUND=/path/to/file.mp3 python ict_alerts.py`، ولإيقاف النغمة الخاصة: `ALERT_SOUND=off`. للتجربة: `python -c "from ict_alerts import notify; notify('TEST')"`.
- **تيليجرام:** أنشئ بوتاً من BotFather ثم:
  ```
  export TELEGRAM_TOKEN="..."
  export TELEGRAM_CHAT_ID="..."
  ```

## حاسبة اللوت والجلسات والأخبار

- **اللوت:** ضع رصيدك فيظهر الحجم في كل تنبيه: `BALANCE=1000 python ict_alerts.py`. يُحسب من مسافة وقف الخسارة ومن **مواصفات وسيطك في `markets.json`** (حجم العقد وTick Value وأقل لوت وخطوته)، ويُقرَّب لأسفل. إن لم تُملأ المواصفات يكتب البوت `Lot: not calculated` ولا يخمّن. (خيار قديم: `CONTRACT_XAUUSD=100` يُستخدم كافتراض منك ويُوسم بذلك.)
- **الجلسات:** كل تنبيه يذكر الجلسة (لندن، نيويورك، أو تداخلهما) من 08:00 إلى 17:00 بتوقيت المدينة. `SESSION_ONLY=1` يمنع التنبيهات خارجها.
- **الأخبار:** يجلب البوت تقويم الأخبار المجاني كل ساعة، فيرسل تنبيهاً قبل الخبر القوي بـ30 دقيقة، ويضيف تحذيراً لأي إشارة قريبة من الخبر. `NEWS_BLOCK=1` يمنع الإشارات قربه، و`NEWS=0` يوقف الميزة.

## نتيجة الصفقات (ربح أو خسارة)

بعد كل إشارة دخول يتابعها البوت على الشموع التالية ويرسل لك تنبيهاً:

- `RESULT: WIN +2.0R`: وصل السعر إلى الهدف بعد أن دخل الصفقة.
- `RESULT: LOSS -1R`: ضرب وقف الخسارة.
- `NOT FILLED`: لم يصل السعر إلى الدخول خلال 24 شمعة، فألغِ الأمر المعلق في MT5.

يضيف أيضاً حساب **كل الصفقات**: `Total: 5 trades, 3 wins, 2 losses (win rate 60%, +4.0R)`، أي العدد والرابحة والخاسرة ونسبة الربح والمحصلة. وللتفصيل في أي وقت: `python stats.py` (الكل)، أو `python stats.py kind` (حسب الاستراتيجية)، أو `python stats.py symbol` (حسب الرمز)، أو `python stats.py timeframe` (حسب الفريم). وتُحفظ كل النتائج في ملف `results.csv` في مجلد البوت (R تعني مضاعف المخاطرة، و1R هو ما تخسره إذا ضرب الوقف).

- المحاكاة تفترض أن الأمر دخل لحظة لمس السعر ولا تشمل السبريد، وإذا لمست شمعة واحدة الوقف والهدف معاً تُحسب خسارة. والنتيجة الفعلية في MT5 قد تختلف قليلاً.
- المتابعة تعمل بالذاكرة: إذا أوقفت البوت تُنسى الصفقات المعلقة، أما النتائج المسجلة فتبقى.
- لإيقافها: `TRACK=0`.

## افتتاح السوق الأمريكي

أقوى الحركة غالباً في أول ساعة بعد افتتاح الأسهم الأمريكية (09:30 بتوقيت نيويورك، وهو 16:30 بتوقيت الأردن في الشتاء، وقد يكون 15:30 في الصيف).

- ينبهك البوت **قبل الافتتاح بـ15 دقيقة** وعند الافتتاح.
- كل إشارة تظهر من نصف ساعة قبل الافتتاح حتى ساعتين بعده يضاف لها سطر `US OPEN window`.
- `US_OPEN_ONLY=1`: لا يرسل إشارات الدخول إلا في هذه النافذة (التنبيهات المبكرة لا تتأثر).
- `US_OPEN_ALERTS=0` يوقف تنبيهات الافتتاح.
- الحركة السريعة تعني سبريد أوسع وانزلاقاً، فاحذر من الأوامر القريبة من الأخبار.

## الفريمات والسكالب والسوينغ

يحلل البوت **ستة فريمات**: 1 دقيقة و5 دقائق و15 دقيقة (**سكالب**)، وساعة و4 ساعات ويومي (**سوينغ**). كل تنبيه يحمل سطر `Timeframe: 5m (scalp)` ثم سطر `Trends:` فيه اتجاه كل فريم، مثل `Trends: 1d up | 4h up | 1h flat | 5m down`، ويقول هل الفريمات الأعلى توافق الصفقة أم تعاكسها. الصفقة مع الفريمات الأعلى أقوى عادةً.

- لتقليل الكثرة: `TIMEFRAMES=5m,15m,1h,4h python ict_alerts.py` (القائمة الكاملة 1m,5m,15m,1h,4h,1d).
- فريم الدقيقة كثير الإشارات الكاذبة، وأنصح بتجربته على الحساب التجريبي فقط.
- بيانات 4 ساعات للذهب والمؤشرات تُبنى من شموع الساعة لأن Yahoo لا يوفرها.
- التنبيهات المبكرة (سحب السيولة وFVG وOB) تعمل افتراضياً على 15m وما فوق: `EVENT_TIMEFRAMES=5m,15m,1h`.

## RCT: ارتداد واستمرار الاتجاه

- **استمرار (Continuation):** اتجاه واضح (السعر فوق EMA50 فوق EMA200 أو العكس)، ثم ارتداد السعر إلى EMA50 خلال آخر 6 شموع، ثم شمعة تعود مع الاتجاه وتغلق فوق/تحت الشمعة السابقة. الدخول عند إغلاقها.
- **ارتداد (Reversal):** RSI متطرف (تحت 30 أو فوق 70)، والسعر يكسر أدنى/أعلى 20 شمعة (سحب سيولة)، ثم شمعة رفض (Hammer أو Shooting star أو ابتلاع). هذه صفقة **عكس الاتجاه** فخطرها أعلى، فصغّر حجمها.
- وقف الخسارة خلف آخر قاع/قمة، وبحدود 0.3 إلى 4 ATR، والهدف RR 2.
- لإيقافها: `RCT=0`.

## تنبيهات مبكرة (سحب السيولة وFVG وOrder Block)

بالإضافة إلى إشارة الدخول الكاملة، يرسل البوت تنبيهاً عند ظهور كل عنصر على آخر شمعة مغلقة:

- `SWEEP`: سحب سيولة (اختراق أعلى قمة أو أدنى قاع في آخر 10 شموع ثم إغلاق عائد داخل النطاق).
- `FVG`: فجوة قيمة عادلة بحجم لا يقل عن نصف ATR (لتجنب الفجوات الصغيرة).
- `OB`: Order Block، آخر شمعة معاكسة قبل اندفاع قوي.

هذه تنبيهات **انتباه وليست إشارة دخول**. أقواها أن يأتي سحب سيولة ثم اندفاع ثم FVG، وهذا ما يرسله البوت كإشارة كاملة.

- لتحديد المطلوب: `EVENTS=sweep,fvg` أو `EVENTS=none` لإيقافها (هي كثيرة، خصوصاً على البتكوين).
- **افتتاح الجلسات:** ينبهك البوت عند بدء جلسة لندن وجلسة نيويورك. لإيقافه: `SESSION_ALERTS=0`.

## التأكيدات الكلاسيكية

كل تنبيه ICT يحمل **درجة ثقة من 4** بحسب ما يؤكده من الأمور التالية:

- `trend`: اتجاه المتوسطين EMA50 وEMA200 يوافق الصفقة (شراء مع الصاعد، بيع مع الهابط).
- `fib`: سعر الدخول داخل منطقة فيبوناتشي 0.5–0.786 للموجة من سحب السيولة إلى الاندفاع.
- `level`: الدخول قريب من قمة أو قاع سابق (مستوى دعم أو مقاومة).
- `candle`: شمعة ابتلاع أو شمعة بذيل طويل (Hammer / Shooting star).

مثال: `Confluence: 3/4 (trend, fib, candle)`.

لتصفية الإشارات الضعيفة: `MIN_SCORE=2 python ict_alerts.py` (لا يُرسل تنبيه ICT إلا إذا كانت درجته 2 أو أكثر).

**إشارة كلاسيكية مستقلة** تظهر بعنوان `CLASSIC ALERT`: اتجاه واضح، وارتداد السعر إلى منطقة فيبوناتشي 0.5–0.786 من آخر موجة، وشمعة انعكاس. الدخول عند إغلاق شمعة الانعكاس، ويُوضع أمر Limit عنده. ولإيقافها: `CLASSIC=0`.

المتوسطات تحتاج 200 شمعة على الأقل، وهي موجودة في البيانات المجانية.

## اختبار على بيانات تاريخية

```
python backtest.py BTCUSD 30
```

يحاكي الأوامر على آخر 30 يوماً (للذهب والمؤشرات الحد الأقصى 60 يوماً)، ويطبع عدد الصفقات ونسبة الربح والمحصلة بوحدة R، مع تفصيل حسب درجة الثقة، لترى هل رفع الدرجة يحسّن النتائج فعلاً.

- لا يشمل السبريد ولا العمولة ولا الانزلاق، فالنتائج الحقيقية أسوأ.
- أقل من نحو 30 صفقة لا تدل على شيء.
- الماضي لا يضمن المستقبل.

## ملاحظات

- حجم الصفقة غير محسوب في التنبيه لأنه يختلف حسب الوسيط وحجم العقد، فاحسبه بنفسك من مسافة وقف الخسارة (Risk distance) والمخاطرة التي تناسبك.
- المنطق مطابق للنسخة الأصلية، ومنه أن أمر الـ Limit لا ينتهي ما دام معلقاً، فألغِ يدوياً الأوامر التي لم يعد لها معنى.
- لم أجرّب الاتصال بمصادر الأسعار من بيئة التطوير لأن الإنترنت كان مقيداً فيها، فجرّب أول تشغيل وأخبرني بأي رسالة خطأ تظهر.
- وضع MetaApi (`ict_smc_bot.py`) يحتاج رصيداً في حسابك على MetaApi.

## إصلاحات الأولوية 0 (مراجعة هندسية)
- **لا أوامر حقيقية أبداً:** `ict_smc_bot.py` لا يرسل أي أمر؛ `DRY_RUN` يُتجاهل (تنبيهات فقط).
- **لا إعادة رسم:** قرار الدخول يعتمد على آخر شمعة **مغلقة** فقط، وليس سعر الشمعة الجارية.
- **فحص جودة البيانات** يتجاهل الشمعة الجارية (لكن حداثة البيانات تُفحص عليها).
- **PDH/PWH/PWL** في `structure.py` تدعم تقويم الفوركس/CFD (يوم يبدأ 17:00 نيويورك، الأسبوع من أحد المساء) عبر `calendar="ny17"`؛ الكريبتو `utc`.
- ملاحظة: `structure.py` لم يُربط بعد بالتنبيهات الحية.

## المحرك الانتقائي (الافتراضي الآن) — إشارات فقط
ملف `selective.py`. يعطي إشارة فقط عند اكتمال كل الشروط الإلزامية، وإلا يطبع `WAIT` مع السبب.
- **الأدوار:** H4 وH1 = الاتجاه ومناطق الدعم والمقاومة، M15 = الإعداد (FVG أو Order Block)، M5 = شمعة التأكيد. M1 لا يصدر إشارات.
- **إلزامي:** (1) توافق الاتجاه H4/H1/M15، (6) عودة حقيقية (retest) لمنطقة صالحة، (7) شمعة M5 **مغلقة** (شراء: Close>Open، بيع: Close<Open) تتكوّن عند الـretest أو بعده، (8) سبريد وتكلفة ونسبة ربح/خسارة مقبولة، والبيانات `LIVE`.
- **اختياري ويُحسب في الدرجة /8:** دعم/مقاومة، سحب سيولة، BOS/MSS، FVG/OB. الحد الأدنى الافتراضي 5 من 8 (`MIN_CONFLUENCE`).
- **FVG صالح:** ثلاث شموع حقيقية + شمعة وسطى displacement + سياق هيكلي + غير مستهلكة (fresh أو partial حتى 50%).
- **OB صالح:** أصل displacement كسر الهيكل (BOS/MSS)، لم يُلمس من قبل، لم يُغلق السعر عبره.
- **الدعم/المقاومة:** تجمعات swing مؤكدة (لمستان على الأقل؛ 3 فأكثر = قوية). كسر الذيل (wick) لا يلغي المنطقة، **الإغلاق** خلفها بمقدار 0.25 ATR يلغيها ويقلب دورها.
- **التكلفة:** السبريد مطلوب. اكتبه في الاختصار مثل `SPREAD_XAUUSD=0.30` (بوحدات السعر). بدونه لا إشارة (`WAIT`)، إلا إذا فعّلت `ALLOW_UNKNOWN_COST=1` فتظهر الإشارة موسومة `COST UNVERIFIED`.
- **قفل لكل سوق:** إشارة نشطة واحدة لكل سوق، لا تكرار، لا شراء وبيع معاً. الحالة محفوظة في `signals_state.json` وتبقى بعد إعادة التشغيل. تُحرَّر عند WIN/LOSS/NOT FILLED أو بعد 6 ساعات.
- **حالة البيانات:** LIVE / HISTORICAL / SIMULATED / STALE / DISCONNECTED. غير LIVE = لا إشارة.
- التشغيل: `ENGINE=selective` (الافتراضي) أو `ENGINE=legacy` (المحرك القديم كما كان) أو `ENGINE=both`.
- **اختبار تاريخي:** `backtest_selective.py` (replay شمعة بشمعة مع التكاليف وتقسيم in/out-of-sample). لم يُشغَّل على بيانات حقيقية بعد، فلا توجد نسبة نجاح موثّقة ولا يوجد ادعاء بـ70%.

## وحدة ICT + SMC + السيولة (`ict_engine.py`)
- **السيولة (M15):** BSL/SSL، قمم وقيعان متساوية (EQH/EQL)، أعلى/أدنى اليوم السابق، أعلى/أدنى **الجلسة السابقة** (آسيا 00–07، لندن 07–13، نيويورك 13–21 بتوقيت UTC، بلا تعديل للتوقيت الصيفي)، قمم وقيعان swing مؤكدة، ومستوى لا يُستعمل إلا إذا لم يُلمس.
- **Sweep ≠ Breakout:** sweep = ذيل يخترق المستوى والشمعة **تغلق عائدة** خلفه. إغلاق خلف المستوى = breakout. وSweep يُستهلك إذا أغلقت شمعة لاحقة خلف المستوى أو كُسر طرف الـsweep.
- **تسلسل الانعكاس:** SSL/BSL صالح ← sweep مؤكد ← MSS (CHoCH + displacement) ← FVG و/أو OB صالح من نفس الحركة ← retest ← شمعة M5 مغلقة ← OHLC والسبريد والتكلفة وR:R ← الإشارة. المنطقة يجب أن تكون في discount للشراء وpremium للبيع.
- **الاستمرار:** محاذاة H4/H1، بنية M15، سحب إلى FVG/OB أو دعم/مقاومة، وتأكيد M5 مغلق (القواعد القديمة كما هي). D1 يعارض = WAIT للاستمرار (إن توفرت بياناته).
- **ضد الاتجاه:** يُسمح فقط بتسلسل انعكاس **كامل**، وإلا WAIT.
- **لا إعادة استخدام:** كل حدث سيولة وكل FVG/OB يعطي إشارة واحدة فقط (محفوظ بعد إعادة التشغيل).
- **M1:** للتوقيت فقط ويظهر في التقرير، لا يُنتج ولا يمنع أي إشارة. D1/M1 اختياريان وفشل جلبهما لا يوقف شيئاً.
- **التقرير:** كل إشارة وكل WAIT يشرح: اتجاه HTF، السيولة المسحوبة، BOS/MSS، صلاحية FVG/OB والـretest، شمعة M5 (OHLC)، الدخول والإبطال وSL وTP، وأسباب الانتظار. للـWAIT الكامل شغّل بـ `VERBOSE=1`.
- لا توجد نسبة نجاح موثّقة. 70% لا يُدّعى قبل اختبار خارج العينة وتجريبي أمامي (forward) بعينة كافية.

## تنبيهات الدخول بالعربية
تنبيه الدخول من المحرك الانتقائي يصدر الآن بالإنجليزية افتراضياً (`ALERT_LANG=en`). للعربية: `ALERT_LANG=ar`. المصطلحات الفنية (FVG, OB, MSS, SSL) تبقى بالإنجليزية.

## الصوت
الصوت (والإشعار العالي) فقط عند **صفقة جاهزة للدخول**. الجلسات والأخبار وافتتاح السوق الأمريكي ونتائج الصفقات وتنبيهات التحذير المبكر (sweep/FVG/OB) تظهر بإشعار هادئ بلا صوت. في Telegram تصل الرسائل غير الدخول بدون صوت.

## ألوان تنبيه الدخول
**BUY أزرق، SELL أحمر:** دائرة ملونة 🔵/🔴 في عنوان الإشعار ونصه وفي Telegram، ولون الشاشة (أزرق/أحمر) في Termux، ولون ضوء الإشعار (LED) إن كان جهازك يدعمه. الإشعارات الأخرى بلا لون.

## صمت كامل إلا عند صفقة
الصوت والإشعار على الهاتف **فقط** لإشارة دخول جاهزة. كل شيء آخر (جلسات، أخبار، افتتاح السوق الأمريكي، نتائج الصفقات، إنذارات sweep/FVG/OB) يُطبع على شاشة Termux فقط بلا إشعار ولا صوت. لإظهارها كإشعار هادئ بلا صوت: `INFO_NOTIFY=1`.

## الفحص الشامل والإصلاحات (test_audit.py)
**ما فُحص:** 120 حالة بيانات عشوائية (تقلب عالٍ/منخفض، شموع مسطحة، مدى صفري) بلا أي انهيار؛ إضافة شموع مستقبلية لا تغيّر القرار (لا look-ahead)؛ الشموع المكررة؛ السبريد المجهول؛ إعادة التشغيل.
**ما أُصلح:**
- **كاش للشموع (45 ث):** كان المحركان يحمّلان البيانات نفسها مرتين، مما قد يسبب حظراً من Yahoo.
- **التايم فريمات الافتراضية** مع المحرك الانتقائي: `5m,15m,1h,4h` بدل ست فريمات (لا 1m ولا 1d).
- **فحص جودة البيانات** للمحرك الانتقائي (ترتيب، تكرار، OHLC مستحيل، قفزة شاذة) قبل أي قرار.
- **حجب الأخبار عالية التأثير** (30 دقيقة قبل و15 بعد) افتراضياً مع المحرك الانتقائي: `NEWS_BLOCK=0` للإيقاف. مصدر الأخبار غير مؤكد من هاتفك: إن ظهر `news calendar unavailable` فالحجب غير فعّال.
- **حد المخاطرة اليومي:** بعد 3 خسائر متتالية (أو خسارة 1.5% من الحساب في اليوم، أي 6R عند مخاطرة 0.25% للصفقة) لا إشارات جديدة حتى اليوم التالي بتوقيت UTC. يعمل مع التتبع (`TRACK=1`). الإعدادات: `MAX_DAILY_LOSSES` و`MAX_DAILY_LOSS_PCT` و`RISK_PERCENT` (الافتراضي 0.25 للتجربة الورقية) و`MAX_DAILY_LOSS_R` (يلغي الحساب التلقائي، و0 للإيقاف). التكاليف غير مضمّنة في هذا الحساب.
- **حجم اللوت** يظهر في تنبيه الدخول عند ضبط `BALANCE` (مع `CONTRACT_<SYMBOL>` أو مواصفات موثّقة).
- **إعادة تشغيل تلقائية** بعد 30 ثانية عند أي انهيار غير متوقع، ونبضة "bot is running" كل ساعة.
- شموع مكررة تُحسب مرة واحدة.
**ما لا يزال غير مثبت:** أداء الاستراتيجية (لا backtest حقيقي)، مطابقة أسعار Yahoo/Binance لأسعار JustMarkets، مصدر الأخبار، والسبريد الفعلي. في اختبار البيانات العشوائية خرجت إشارات بنسبة نحو 1% بلا أي ميزة حقيقية، أي أن غياب الإشارات لا يثبت جودتها ولا وجودها يثبتها؛ الحكم للـbacktest والتجريب الأمامي فقط.

## ملف "نشط" لإشارات أكثر (`PROFILE=active`)
الافتراضي `strict` (متشدد). `PROFILE=active` يعطي إشارات أكثر: حد التوافق 4 من 8 بدل 5، نافذة retest أطول (5 شموع M5)، مناطق أقدم، وFVG حتى 70% مملوء. **لا يُخفَّف أي شرط إلزامي**: الشمعة المغلقة، محاذاة الاتجاه أو تسلسل انعكاس كامل، الـretest، التكلفة، الأقفال، حد الخسارة اليومي. الإشارات بهذا الملف تحمل وسم ACTIVE. إشارات أكثر تعني جودة متوسطة أقل غالباً، ولا توجد نتائج مقاسة تفضّل أحد الملفين: قارنهما بالتتبع.
في سطر الانتظار يظهر `[setup forming: reversal stage N/4]` عندما يقترب الإعداد من الاكتمال.

## أخطاء مصدر البيانات (HTTP 404 على الذهب)
`XAUUSD=X` قد يرجع 404 من Yahoo مؤقتاً. صار البوت يجرّب **مضيفين** (query1 ثم query2)، ثم **بديلاً** للذهب `GC=F` (عقود آجلة) لمدة 30 دقيقة لكل الفريمات معاً (لا خلط بين رمزين). عند استخدام البديل يطبع `DATA SOURCE:` وتحمل الإشارة سطر تحذير: سعر العقود يختلف عن الفوري بفارق، فقارن بـMT5 واضبط `OFFSET_XAUUSD`. لفحص المصادر الآن: `python check_feeds.py`.

**تحديث (الذهب):** إن فشل `XAUUSD=X` يُستخدم أولاً `PAXGUSDT` من Binance (رمز مدعوم بالذهب ويُتداول لحظياً 24 ساعة؛ سعره قريب من الفوري لكنه ليس فورياً، ويتغيّر الفارق)، ثم `GC=F` (عقود آجلة، وبيانات Yahoo لها متأخرة نحو 5–10 دقائق، فقد لا تصلح لشمعة M5). لتغيير الترتيب: `FALLBACK_XAUUSD=GC=F,binance:PAXGUSDT`، ولمنع البدائل: `FALLBACK_XAUUSD=none`.

## الصفقات المفتوحة
`python open_trades.py` يعرض الإشارات التي يتابعها البوت الآن (لم تصل TP أو SL) ونتائج اليوم. هذه إشارات البوت، وليست صفقاتك الحقيقية في MT5 (البوت لا يرى حسابك): صفقاتك الفعلية في MT5 تبويب Trade. النتائج المنتهية في `python stats.py`.

- **التقييم من 100 (Score):** HTF 20، السيولة 15، MSS/BOS 15، Displacement 15، FVG/OB 15، تأكيد M5 10، التنفيذ وRR 10. أكثر من 85 مؤهل للإشارة بشرط تحقق الشروط الإلزامية، من 75 إلى 85 WATCH (لا إشارة)، وأقل من 75 REJECT. الدرجة ترتيب لجودة الإعداد وليست احتمال ربح. الحد قابل للتعديل بـ `READY_SCORE` لأغراض الاختبار فقط. ومن دون سحب سيولة لا يمكن عملياً الوصول إلى 86.
- **الحالات النهائية للإشارة:** TP_HIT وSL_HIT وCANCELLED وEXPIRED (تُسجَّل في `signals_state.jsonl` وفي `results` داخل ملف الحالة؛ ملف `results.csv` يبقى بالأسماء win/loss).

## الاختبار التاريخي (Backtest) على بيانات حقيقية

الملف `backtest_runner.py` يقرأ شموع M5 من ملف CSV (تصدير MT5 أو أي ملف بأعمدة time,open,high,low,close) ويبني منها M15 وH1 وH4 وD1، ثم يعيد تشغيل المحرك شمعة بشمعة بدون نظر إلى المستقبل، مع الأقفال وعدم إعادة استخدام المناطق والحماية اليومية والتكاليف، وأي شمعة تلمس الوقف والهدف معاً تُحسب خسارة.

```
python backtest_runner.py --market XAUUSD --m5 XAUUSD_M5.csv --spread 0.26 --tz-offset 3 --out report.json
```

- `--tz-offset`: كم ساعة يسبق توقيت ملف الوسيط توقيت UTC (غالباً 2 أو 3). خطؤه يفسد الجلسات.
- `--spread`: بوحدة السعر. بدونه لا تصدر أي إشارة (التكلفة مجهولة).
- التقرير: النتائج لكل سوق، استمرار مقابل انعكاس، حسب الدرجة، in-sample مقابل out-of-sample، ونوافذ زمنية متتالية للاستقرار، وأهم أسباب منع الإشارات.
- أقل من 200 صفقة لكل سوق يعني أن الأرقام لا تثبت شيئاً، والتقرير يقول ذلك. والنتيجة التاريخية لا تعد بنتيجة مستقبلية.
- لا توجد بيانات داخل المستودع، والاختبارات تستعمل شموعاً عشوائية مصطنعة للتحقق من الكود فقط.
- **تنزيل بيانات البتكوين المجانية:** `python fetch_binance_history.py --symbol BTCUSDT --days 365 --out BTCUSDT_M5.csv` (يعمل على الهاتف في Termux، ويكمل من حيث توقف). أسعار Binance تختلف قليلاً عن وسيطك.
- **الملف active (محدَّث):** يقبل الآن درجة 80 فأكثر (strict يطلب 86). الإشارة بدرجة 80-85 تحمل وسم REDUCED CONFIDENCE / «ثقة أقل». قواعد الأمان (شمعة M5 مغلقة، التكاليف، حالة البيانات، الأقفال، الحماية اليومية 3 خسائر / 1.5%) كما هي في الملفين. أنفع ما يمكن قياسه لاحقاً بالـ Backtest: هل صفقات 80-85 أسوأ فعلاً من 86+؟ (التقرير يفصلها حسب الدرجة).
- **بيانات الذهب (spot) من Dukascopy:** `python fetch_dukascopy_history.py --symbol XAUUSD --days 90 --out XAUUSD_M5.csv` (للـ Backtest فقط، تاريخية وليست حية). تنسيق الملفات مأخوذ من سكربتات عامة وليس من توثيق رسمي، فقارن أول الأسعار المطبوعة بسعر حقيقي قبل الاعتماد عليها. رموز المؤشرات والبتكوين ومقاييس أسعارها غير مؤكدة.

## الملف `loose` (أقل فلتر) وتصحيح مهم
- `PROFILE=loose` يقبل إشارات درجتها **60 فأكثر**، ويعدّ شمعة M5 المغلقة «قوية» أيضاً إذا كان جسمها 60% أو أكثر من مداها، ويحمل وسم LOOSE. حد التوافق يبقى 4 من 8 لأن 60% من 8 هو 5 وهو ما يطلبه strict أصلاً. **لا تتغير الشروط الإلزامية**: شمعة M5 مغلقة، التكلفة، حالة البيانات، الأقفال، الحماية اليومية، واتجاه الفريمات أو تسلسل انعكاس كامل. الجودة المتوسطة أقل بوضوح ولا توجد نتيجة مقاسة تثبت أنه يربح.
- **تصحيح:** كان البوت الحي (`ict_alerts.py`) يفرض حد الدرجة 86 حتى مع `PROFILE=active` (متغير READY_SCORE غير المضبوط كان يلغي قيمة الملف). صار كل ملف يحتفظ بقيمه، ولا يُغيَّر إلا ما تضبطه بمتغير. لذلك الملف active لم يكن 80 فعلاً في البث الحي قبل هذا الإصلاح.

## مراجعة الإشارة بالذكاء الاصطناعي قبل الدخول
- عند كل **إشارة دخول** ينسخ البوت إلى حافظة هاتفك نصاً جاهزاً: طلب مراجعة + الإشارة كاملة (يحتاج تطبيق Termux:API)، ويحفظه أيضاً في `last_signal_review.txt`. الصقه في محادثة مع المساعد ليحلّله كرأي ثانٍ: مدى توافقه مع القواعد، نقاط الضعف والمخاطر، وما تتحقق منه في MT5.
- هذا رأي مراجع وليس تنبؤاً بالسعر ولا ضماناً. `REVIEW_COPY=0` يلغيه. لا يتصل البوت بأي خدمة ذكاء اصطناعي (لا تكلفة ولا مفاتيح).


## Several signals per market
`MAX_ACTIVE` (default 3) = open signals allowed on one market at once; `ALLOW_OPPOSITE=0` stops a BUY and a SELL being open together. `MAX_ACTIVE=1` restores the old one-signal lock. The daily risk guard still counts every loss, so stacking cannot bypass it.

## Scalp profile
`PROFILE=scalp`: quick trades. Target 1:1.2 (strict is 1:2), stop at most 2 M15 ATR, score gate 73, net R:R after costs 0.9+. Entry rules are active's. Direction comes from M5 + M1 structure (`ltf_bias`) instead of H4 + H1: both must agree with the trade (if M1 candles are unavailable M5 alone decides). M15 no longer has to agree (it still supplies the zones and the sweep). Only a trade with BOTH H4 and H1 against it is still blocked, and D1 no longer blocks. Not measured yet: backtest it before trusting it (`python backtest_runner.py ... --profile scalp`).

## Coloured management alerts
Green `TRADE +1R` = in profit, move the stop to the entry. Yellow `REVERSAL WARNING` = profit is fading, consider moving the stop to the entry. Red band `CLOSE NOW` = profit (at least +0.5R earlier) is gone and price is back at the entry: close by hand. `RESULT: WIN` is green, `RESULT: LOSS` red. Entries stay blue (BUY) / red (SELL). Messages only, never orders; `MANAGE_SOUND=0` mutes the tone.

## US index hours
US30 and US100 use free Yahoo feeds that are only live in the US cash session (09:30-16:00 New York, Mon-Fri). Outside it the bot prints `MARKET CLOSED (... opens in Xh Ym)` and does not scan or fetch. `US_HOURS_ONLY=0` turns this off. Holidays are not listed (the stale-data check still blocks them).

## Analyse now
`python analyze_now.py XAUUSD` runs the full selective analysis once and prints the report (nothing saved, no sound). Works with `PROFILE=scalp` etc.

`python analyze_now.py` also prints a `Direction:` line (H4 to M1 structure) and says if M5 and M1 agree.

`python analyze_now.py` also prints the Fibonacci of the latest M15 leg: 50 / 61.8 / 70.5 / 78.6% retracements, the 62-79% OTE zone, 1.0 / 1.272 / 1.618 extension targets and whether price is inside the OTE. Informational only: it does not create or block signals.

## Sweep, counter-trend, timeframes
`PROFILE=scalp` now requires a valid liquidity sweep before an entry (`REQUIRE_SWEEP=0/1` overrides it for any profile). A reversal entry (sweep, MSS, FVG/OB, retest) against H4/H1 is labelled COUNTER-TREND in the alert. Every alert has a `Timeframes` line with the structure of M1, M5, M15, H1 and H4 against the trade (check = agrees, cross = against, ? = unknown). Information only: M1 never blocks.

`python calc_offset.py XAUUSD <MT5 Bid now>` prints the OFFSET_XAUUSD value (broker price minus the feed price).

## Hourly "why no signal" summary
Every hour the bot prints `LAST HOUR: N signal(s)` and, per market, the top 3 reasons its scans waited (for example `7x scalp bias: M# down, M# up ...`). Use it to see which rule blocks the signals before changing anything.

## Swing profile
`PROFILE=swing`: slower, bigger trades with the full rule set (H4/H1 alignment or a complete reversal, D1 context, sweep, FVG/OB, retest, M5 confirmation). Target 1:3, stop up to 4 M15 ATR, score gate 80, 5 confluences, zones up to 4 days old. A signal stays open 72 h (`SIGNAL_TTL_HOURS` overrides). Fewer signals; not measured yet.

## Several profiles at once
`PROFILE=all` (or a list such as `PROFILE=scalp,swing`) checks every listed profile on each scan; the first one whose rules pass gives the signal (strict, swing, active, scalp in that order, so the most selective label wins). The same setup is never sent twice (shared signal ids and locks). More signals than any single profile, and each keeps its own rules; the daily risk guard still counts every loss. `python analyze_now.py` accepts the same list.

## Fibonacci golden zone
`PROFILE=golden` = active entry rules, but a signal is only given when the entry sits in the 62-79% golden zone of the latest M15 leg (an up leg for a buy, a down leg for a sell), target 1:2. `REQUIRE_FIB=1` adds the same rule to any profile. Every signal shows a `Fib:` line with the retracement of the entry. `PROFILE=all` includes golden (after strict and swing).

`ALLOW_UNKNOWN_COST` now defaults to on: when a market has no verified spread the signal is still given and labelled `COST UNVERIFIED`. `ALLOW_UNKNOWN_COST=0` makes the cost check block it instead. Fill the real spread in markets.json (or SPREAD_<SYMBOL>) to remove the label.

When the bot starts (and again at every US open and close) it prints the state of US30 / US100: `MARKET IS OPEN now`, `market closed, opens in ...` (with the opening time in your phone's own timezone). At the open it also shows a green `US MARKET OPEN` notification with the tone. `US_HOURS_ONLY=0` turns this and the closed-market skip off.

## Forex profile (`PROFILE=forex`, EURUSD / GBPJPY / JPYGBP)
- Direction and bias: H4 + H1. The signal is created by the **closed M15 candle** (primary confirmation); the closed M5 candle only adds precision points and can never trigger a signal alone. The M15 candle must have closed within the last 7 minutes.
- Score 0-100: H4/H1 alignment 15, liquidity sweep 15, BOS/CHoCH 15, FVG 10, order block 10, retest 15, M15 confirmation 10, M5 confirmation 5, S/R alignment 5. Below 70: no signal. 70-79 moderate, 80-89 strong, 90+ very strong. It ranks setup quality; it is NOT a win probability.
- Two targets: TP1 at 1:1.5 (take partial, move the stop to entry) and TP2 at 1:3. Results in `results.csv` are judged on TP2/stop.
- Shown for every signal: stop distance in pips, the stop in M15 ATR, the cost assumed (spread unverified until `markets.json` is filled).
- No signal during the weekend, the 21:00-24:00 UTC rollover, or when the M15 ATR is more than 2.5x its recent median. One open signal per symbol. Duplicate setups are blocked by the shared signal ids.
- The forex profile is only applied to forex pairs; with `PROFILE=all` forex pairs use it and every other market keeps the other profiles. Run alone with `PROFILE=forex SYMBOLS=EURUSD,GBPJPY`.
- Not yet verified: the broker symbol names/suffixes, spreads and specs (they must be copied from MT5 into `markets.json`), and the performance (no backtest has been run on forex data).

## Gold price link and US feeds
`python calc_offset.py XAUUSD <MT5 Bid now>` saves the broker-minus-feed difference in offsets.json; the running bot picks it up by itself and analyze_now uses it (OFFSET_<SYMBOL> still overrides). `--show` lists it, a 0 value removes it.
US100 / US30 now use the E-mini futures (NQ=F, YM=F, about 23 h a day) so they work outside the 09:30-16:00 New York cash session; `US_FEED=cash` returns to ^NDX / ^DJI (then "market closed" outside that session). The futures price differs from your CFD by a small basis: set it with calc_offset.py.

`FEED_<SYMBOL>=binance:PAXGUSDT` (or `yahoo:GC=F`) makes that feed the first choice for a market, for example `FEED_XAUUSD=binance:PAXGUSDT` takes gold from Binance and never asks Yahoo. PAXG is a gold-backed token: its price follows spot gold closely but not exactly, so set the offset with calc_offset.py.

## Regular market report
At start and then every `REPORT_MINUTES` (default 60, 0 = off) the bot prints one organised block: a line per market with the price (offset applied), the structure direction of H4, H1, M15, M5 and M1, whether M5 and M1 agree (scalp bias) and the main reason it is waiting. Together with the hourly `LAST HOUR` summary and the entry alerts this gives a regular, readable analysis.

## Lot size, specifications and the dollar
- Lot size: set `BALANCE=<your balance>` in the shortcut; each alert then shows the lot (rounded down to the broker step). It needs the verified MT5 specification of the symbol: fill it with `python set_spec.py XAUUSD tick_size=0.01 tick_value=1 spread=0.25 commission_per_lot=0 product_type=spot_cfd` (values from MT5 > symbol > Specification, nothing is guessed; the command prints what is still missing). `python markets.py` shows every market.
- Dollar monitor: the US dollar index (Yahoo DX-Y.NYB) is shown at the top of every market report and, for XAUUSD / EURUSD / BTCUSD, as a context line in each signal saying whether the dollar trend supports or opposes the trade. Context only, it never blocks a signal. `USD_MONITOR=0` turns the signal line off.

## Tightened filtering (default on)
- Phone alert only at score **82+** (`MIN_NOTIFY_SCORE`); 75–81 prints `WATCH` in the console only.
- COUNTER-TREND needs score **90+** and a strong confirmation candle (`COUNTER_TREND_MIN_SCORE`, 0 = off).
- Entry needs an MSS/CHoCH with displacement (≥1 M15 ATR) **and** a valid FVG (`REQUIRE_MSS_FVG=0` to relax).
- Net R:R ≥ **1.5** after the spread × 1.25 (`MIN_NET_RR`, `SPREAD_MARGIN`); scalp target raised to 1:2.
- Killzones UTC: London 07–11, New York 12–16 (`KILLZONE_LONDON=7-11`, `KILLZONE_NY=12-16`, `KILLZONES=0` = off).

## Two modes: SCALP and SWING (`PROFILE=scalp,swing`)
| | SCALP | SWING |
|---|---|---|
| Trend (must agree) | H1 + M15 | Daily + H4 |
| Zone of interest | M15 FVG/OB, retest on M5 | H1 FVG/OB (sweep and MSS read on H1) |
| Entry confirmation | closed M5 + last closed M1 and M3 | closed M15 + closed M5 agrees |
| Time (UTC) | London 08:00-11:00, New York 13:00-16:30; muted otherwise | all day except 20:00-22:00 (not crypto) |
| Score / net R:R | 85+ / 1.5+ after spread x1.25 (target 1:2, TP1 1:1) | 80+ / 3.0+ after spread x1.25 (target 1:3.5, TP1 1:1.75) |
Both: never against their own trend; strict sequence sweep -> MSS (displacement >= 1.5 ATR) -> retest of a FRESH FVG/OB;
signal cancelled if price already went >50% of the way to TP1 before coming back; at +1R an alert "MOVE SL TO ENTRY".
`KILLZONES=0` switches the time filters off. Signals only; no measured win rate.

### More signals (optional, each lowers quality)
SWING now also accepts a fresh H4 FVG/OB as the zone of interest after an H1 sweep + MSS (on by default).
Relax on purpose with env variables: `MIN_DISPLACEMENT=1.2` (default 1.5), `LATE_ENTRY_FRAC=0` (never cancel late entries),
`MIN_NET_RR`, `KILLZONES=0`, `KILLZONE_LONDON=7-12`, `KILLZONE_NY=12-17`.

## Strategy per pair (selector)
Every pair only runs the strategies that suit it (`PAIR_STRATEGIES` in ict_alerts.py): gold scalp/swing/golden/active/strict;
BTC and indices scalp/swing/active/strict; EURUSD/GBPJPY/JPYGBP forex/swing/scalp. All allowed strategies are evaluated;
the best scoring one that passes gives the signal and the alert shows how many agree. `PAIR_STRATEGIES=0` = old behaviour.
This is a rule-based selector, not a trained model; no profit is promised.

## Seven markets
XAUUSD, NAS100 (US100), US30, BTCUSD, EURUSD, GBPJPY and **DAX40** (opt-in: `SYMBOLS=BTCUSD,XAUUSD,US100,US30,EURUSD,GBPJPY,DAX40`).
DAX40 uses the free Yahoo `^GDAXI` cash index, so it only scans during Xetra hours 09:00-17:30 Frankfurt (`DAX_HOURS_ONLY=0` to disable).
Your broker's name (GER40 / DE40 / DAX40.m ...) is never assumed: copy it from MT5 > Market Watch > Specification and run
`python set_spec.py DAX40 ...` like the other markets. Test one market first: `python analyze_now.py DAX40`.

## KENAN TRADER AI signal layout, VWAP, ADX, TP3
- Alerts use the KENAN TRADER AI layout (MARKET, DIRECTION, SIGNAL STATUS, ENTRY, STOP LOSS, TP1/TP2/TP3 ... INVALIDATION CONDITION).
  `SIGNAL_FORMAT=classic` brings back the older text.
- TP1 = half of TP2 (move the stop to entry), TP2 = the profile target, TP3 = 1.5 x TP2 distance (runner).
- Session VWAP (anchored per market: crypto 00:00 UTC, US indices 09:30 New York, DAX 09:00 Berlin, FX/gold 17:00 New York) and
  ADX(14) on M15 are context only: up to +3 points each (+6 max, capped at 100), never an entry on their own and they never
  replace a mandatory ICT condition. Without volume in the feed (most Yahoo FX/index data) VWAP uses equal weights and says so.
- COUNTER-TREND needs a complete reversal (sweep, CHoCH/MSS, displacement, FVG, retest), a closed confirmation candle and
  score 70+ (`COUNTER_TREND_MIN_SCORE`); a phone alert still needs the profile score gate (82+ by default), so in practice the higher of the two applies.

## Zone-reached explanation
When price returns into a FVG / order block created by a complete sweep + MSS but the entry candle has not closed yet, the bot
prints (once per zone, no sound) a short plain explanation: what happened in order, what it waits for, where the setup is
cancelled, and `WAITING FOR CANDLE CONFIRMATION - do not enter yet`. Arabic with `ALERT_LANG=ar`. `ZONE_WATCH=0` turns it off.

## Paper bot (simulation only): `paper_bot.py`
A separate, simple bot: EMA 9/21 cross + RSI 50 on BTCUSDT 15m (public Binance candles, no API key). It keeps a virtual
balance of 1000 with SL 1.5%, TP 3%, 1% risk per trade, slippage 0.05% and fee 0.1% per side. It cannot place real orders.
Install: `pip install requests python-dotenv`, copy `.env.example` to `.env` (optional), run `python paper_bot.py`
(`--once` checks one time). Log: `trading_bot.log`; trades: `paper_trades.csv`; state: `paper_state.json`.

## Volume confirmation of the displacement candle (default on)
A displacement only counts when, at its close, ALL hold: volume >= 1.5 x the average volume of the previous 20 candles (the
current one excluded), body > 1.2 x the average body of those 20, and the candle broke the structure (MSS/CHoCH) and left a FVG.
Multipliers live at the top of `indicators.py` (`VOLUME_MULT`, `BODY_MULT`, `VOLUME_LOOKBACK`) or per run with `VOLUME_MULT=`,
`BODY_MULT=`; `VOLUME_FILTER=0` turns it off. Where the feed has no volume (many Yahoo forex/index series) the volume rule is
skipped and the alert says `Volume: n/a`; `VOLUME_REQUIRED=1` rejects such signals instead. Alerts show `Volume Spike: 1.8x Avg`.

## More signals: `SIGNAL_LEVEL`
The bot scans every minute (new candles are picked up as soon as they close). How many signals you accept is one switch:
`SIGNAL_LEVEL=strict` (default, approved rules), `balanced` (displacement 1.2 ATR, volume 1.3x / body 1.1x, late-entry 60%,
trading hours 07-17 UTC, alert score 82/78/80 for scalp/swing/other) or `active` (displacement 1.0, volume 1.0x, no late-entry
cancel, no time filter, alert score 80/76/78). Never relaxed: net R:R floor (1.5 / 3.0), the sweep-MSS-FVG logic, news filter,
duplicate protection. Any explicit setting (`MIN_DISPLACEMENT=`, `READY_SCORE=` ...) beats the preset. More signals means lower quality.

## Audit follow-up
- Alert score gate is now **80** (`MIN_NOTIFY_SCORE`; scalp keeps 85). Scores below show as WATCH on the screen.
- A closed **M15 candle must confirm** every signal (`M15_CONFIRM=0` off; `SIGNAL_LEVEL=active` turns it off).
- News data status: alerts say `NEWS DATA MISSING` / `STALE` instead of "clear" when the calendar is unknown (retry every 10 min after a
  failure). `NEWS_STRICT` is now per market (default `auto`, see "Trial branch: monitoring, news protection and observe modes" at the end): the old meaning (`1`) is the legacy strict-for-all mode.
- Zones already explained are remembered in `zone_seen.json` (24 h) so a restart does not repeat them.
- `ict_smc_bot.py` (legacy MetaApi bot) never sends orders; its docstring now says so.

- News block window is now 15 min before to 30 min after a high-impact event (NEWS_BEFORE_MIN / NEWS_AFTER_MIN change it); alerts show SIGNAL EXPIRY.

## Six alert classes (watch alerts, never entry signals)

While a market is on WAIT the bot tracks each sweep/reversal setup and fires, once per setup, one of: ZONE APPROACH (price within 0.5 ATR of the FVG/OB), ZONE ENTRY (price inside it), REVERSAL STAGE 3 (MSS/CHoCH with displacement after a sweep), RETEST (price returns to the zone), SETUP INVALIDATED (close beyond the sweep extreme or through the zone), and the CONFIRMED BUY/SELL signal itself. Each class has its own vibration pattern and spoken label. Only the CONFIRMED signal is a trade signal; the others say "NOT an entry signal".

State is saved in `alerts_state.json` (survives restarts, forgets setups after 24 h, so no duplicates). Switches: `ALERT_CLASSES=0` (old single zone explanation), `ALERT_VOICE=0` (no speech), `ALERTS_STATE_FILE=<path>`.

## Reversal states and trade journal

Every tracked setup shows one state: REVERSAL DETECTED, REVERSAL DEVELOPING, MSS CONFIRMED, RETEST PENDING, ENTRY CONFIRMED, INVALIDATED (print-only; only ENTRY CONFIRMED is a signal). Finished trades are also written to `journal.csv` (next to `results.csv`, which keeps its old format) with MFE / MAE in R. `python journal.py` prints per-market trades, win rate, avg R, profit factor, max drawdown, average MFE/MAE and false-signal rate (a loss that never reached +0.5R). Fewer than 30 trades means no conclusion.

## Defaults changed: alert score 70, H1 as the general frame

Phone alerts now start at score 70 (`MIN_NOTIFY_SCORE=70`; scalp keeps 85, swing keeps 80; raise it back with `MIN_NOTIFY_SCORE=80`). The general market frame is H1 + M15 trend (`HTF_MODE=h1m15`, set `HTF_MODE=default` for the old H4/H1/M15 rules; swing keeps D1 + H4). A lower score means more but weaker signals: it is a technical rating, not a win probability.

## TP4 / TP5 (display only)

The KENAN signal now also lists TP4 and TP5 (2.0x and 2.5x the TP2 distance) as extended runner levels. The tracker and the results still use TP2 for win/loss; TP4/TP5 are only for you to trail the trade by hand. The bot's order blocks and FVGs are its supply/demand zones.

## New York session engine (phase 1, display only)

`ny_session.py` reads closed M15 candles in America/New_York time (daylight saving handled by the timezone, not a fixed UTC hour). It lists the Asia, London, previous-day and New York opening-range levels and classifies eleven opening scenarios: buy-/sell-side sweep reversals, London High/Low and Previous Day High/Low sweeps, Opening Range Breakout, Failed Breakout, Judas Swing, trend continuation and New York reversal. A sweep alone is shown as UNCONFIRMED; it only becomes a reversal after a close-based structure break with displacement. The result appears at the end of the scan line and in the signal's SESSION line. It does NOT change any signal decision yet. `NY_SESSION=0` turns it off. Not yet measured on real results.

## Market state, IFVG and mitigation blocks (phase 2, display only)

`market_state.py` names the stage the market is in on M15: REVERSAL, LIQUIDITY SWEEP, DISPLACEMENT, RETEST, TRENDING, ACCUMULATION, DISTRIBUTION, RANGING or WAITING FOR CONFIRMATION (strongest evidence first; ADX 25 / 20 and a 20% volatility contraction are plain constants, not tuned on results). It shows as `[state: ...]` on the scan line and `MARKET STATE:` in a signal; `MARKET_STATE=0` turns it off. It never creates or blocks a signal. `structure.py` gained `ifvgs()` (a fair value gap price closed through, now working the other way) and `mitigation_blocks()` (the last opposite candle of a failed swing, after a displaced break); they are tested helpers, not yet part of the entry decision. OTE (0.62-0.79) and the Fibonacci levels 0.5 / 0.618 / 0.705 / 0.786 already existed in `structure.premium_discount`.

## RSI and MACD in the signal (display only)

The KENAN signal now shows `RSI:` (Wilder, 14) and `MACD:` (12/26/9 histogram) on M15 with whether each agrees with the direction, and warns when RSI is stretched against the trade (BUY at 70+, SELL at 30-). They are information for you: they do not create, block or score a signal.

## Performance report by session, market and strategy

`journal.csv` now also stores the entry time, the New York based session (Asia, London, London / New York pre-open, New York open, New York, After hours), the profile (scalp, swing, forex...) and the mode (reversal / continuation). An older journal is upgraded automatically (old rows keep empty new columns, shown as `unknown`). Run `python journal.py` (symbol, session and profile) or pick: `python journal.py session`, `python journal.py profile mode side`. The session view adds a combined "New York (all)" line. Every line shows trades, win rate, total and average R, profit factor, max drawdown, MFE/MAE and false signals; with fewer than 30 trades it says the sample is too small. These are results of your own signals, not a forecast.

## Reversal state machine, one direction at a time, rejection log

`reversal_machine.py` keeps one setup per market and direction, with the stages in order and never skipped: SWEEP DETECTED, MSS CONFIRMED, DISPLACEMENT CONFIRMED, WAITING FOR FVG/OB RETEST, WAITING FOR CANDLE CONFIRMATION, FINAL BUY / FINAL SELL (only the normal signal path issues FINAL: every gate, the closed M5 confirmation candle, and a score of 70+, which is a technical rating and not a win probability). A sweep, an MSS or a CHoCH alone is never an entry; a CHoCH without displacement does not advance. One direction leads per market: the other is shown once as SUPPRESSED with the reason (it conflicts with the leader, or a signal is open) and returns when the leader ends. A setup ends as INVALIDATED (structure level broken), EXPIRED (`WAIT_MSS_BARS`, default 12 M15 candles without an MSS; `SETUP_MAX_BARS`, default 32) or SUPERSEDED (a newer or more advanced setup of the same side). The signal shows `ANALYSIS STAGES:` and `HTF NOTE:` (how H4 and H1 relate to the direction, with the reason when one is against).

Defaults changed: `MAX_ACTIVE=1` and `ALLOW_OPPOSITE=0` (one open signal per market, no BUY and SELL together). Set `MAX_ACTIVE=3 ALLOW_OPPOSITE=1` for the old behaviour.

Every rejection is logged to `rejections.log` (one JSON line per change of reason, per market and side, capped at 512 KB). Read it with `python why.py XAUUSD` (last 10) or `python why.py XAUUSD 30`. The older `reversal_tracker.py` is kept but no longer used by the scan.

## State flip and IFVG watch (analysis alerts, all markets)

`flip_ifvg.py` turns a failed FVG into a reversal setup, without chasing. A **STATE FLIP** needs a full-body M15 close beyond the far edge of the FVG with displacement, and the next closed candle must stay outside (a wick through the edge, or an immediate close back inside, keeps the old scenario alive). The zone then becomes an IFVG and a setup in the other direction starts; the old setup on that FVG is finished. A cooldown per market (`FLIP_COOLDOWN_MIN`, default 60) stops the state flipping back and forth. Then: **IFVG RETEST** when price returns into the zone (never chase: more than 1 ATR away without a retest drops the setup); **IFVG CONFIRMED** when a closed M5 candle closes inside the zone in the trade direction and the next liquidity is at least 1R away, with a suggested entry (50% of the zone), stop (beyond the invalidation plus 0.25 ATR) and targets as analysis. A full M15 body close back through the IFVG invalidates it. Alerts use the layouts of the method (setup / confirmed / state flip) with timeframe, H1 trend, session, reason, invalidation, next liquidity and a 4-condition confluence count (H1 bias, sweep first, strong session, true body break), in Arabic with `ALERT_LANG=ar`. They are analysis and watch alerts only: the bot's real signal is still the FINAL stage of the state machine. `FLIP_IFVG=0` turns it off. Not measured on real results.

## IFVG as a real signal, and your ENTER / WAIT / IGNORE decision

**IFVG signal (`IFVG_SIGNALS=0` turns it off).** A confirmed IFVG (state flip, retest, closed M5 candle inside the zone, 1R of room to the next liquidity) is issued as a real signal only if ALL of these hold: a transparent 100-point score of at least `IFVG_MIN_SCORE` (default 70; 80 when the H1 trend is against it): H1 bias 25 (10 if neutral), sweep first 20, strong session 15, displacement 15, retest and M5 confirmation 15, room to target 10 (5 if 1-2R); gross R:R of at least `IFVG_MIN_RR` (default 2) to the final target; net R:R and cost within the usual limits (spread, commission, slippage); the confirmation candle closed no more than `IFVG_MAX_AGE` seconds ago (default 420); and the market has no other open signal and none in the opposite direction. The score is a technical rating, not a win probability. Otherwise it stays an analysis alert that says why it was not issued (also in `rejections.log`). IFVG signals are tracked like the others with profile `ifvg` and mode `flip`, so `python journal.py profile` measures them separately from the other strategies. Not measured on real results yet.

**Your decision.** Confirmed alerts (the regular FINAL signal, IFVG signal, flip, retest and confirmed) end with three choices and, in Termux, three notification buttons that run `python decide.py <id> enter|wait|ignore`: ENTER prints the entry, stop, targets and R:R (you place the trade yourself) and records that you took it; WAIT prints the exact condition that will decide it; IGNORE records it and the bot stops alerting about that setup. Your choices are written to `decisions.csv` (the bot only reads it). The bot still never trades.

## The 4-condition confluence in every IFVG alert

Every IFVG alert (state flip, retest, confirmed, signal, invalidated) now shows `Confluence [X/4]`, the conditions completed, the conditions missing (or "none") and what the missing ones mean for the trade. The four conditions: H1 bias; a liquidity sweep first; a true body break (IFVG, not a wick); session killzone plus a closed confirmation candle (only counted once the closed M5 candle is inside the zone). Arabic with `ALERT_LANG=ar`. The regular engine signal keeps its own entry checklist.

## Structural Stop Loss (IFVG plan)
- Hard SL = behind the sweep/swing extreme of the last 24 M15 candles up to the break, plus 0.5 ATR (`IFVG_SL_ATR`). Never at the IFVG edge.
- Early Exit (structural invalidation) = a full M15 close beyond the IFVG far edge. It is separate from the Hard SL.
- Optimal Entry = 50%-75% depth of the IFVG (62.5% limit; market if the confirmation close is already in the band).
- R:R, the 2R gate and the cost check use the new wider stop. Tracking uses `market_entry` (limit orders wait for the fill).

## US mode (US100 / US30)
US100 and US30 are reviewed only inside the New York open window, default 09:30-12:00 New York time (`US_NY_WINDOW`, DST-aware). Only when `US_MODE=1` (default off): outside it the scan says WAIT and writes the reason to rejections.log. Structural stop, 4/4 confluence block and ENTER/WAIT/IGNORE options are the same as for the IFVG plan.

**US100 / US30 are ON again at any hour** (default SYMBOLS includes them). The New York window gate is OFF by default; `US_MODE=1` turns it on.

## Gold Asia-range breakout (`asia_breakout.py`, signals only)
XAUUSD only, closed M15 candles. Asia range 19:00-03:00 New York; a breakout candle must close 03:00-08:00 ET (nothing new after 09:30 ET).
Filters: range 1.0-3.0 x H1 ATR; body >= 50% of the candle; close >= 0.1 ATR beyond the edge; tick volume >= 1.2 x the 20-candle average; H1 structure trend agrees. Then: retest of the edge, and a closed M15 confirmation candle. Two closes back inside = fake breakout (cancelled); > 1 ATR beyond the breakout candle without a retest = missed.
Plan: Hard SL behind the retest extreme +/- 0.5 ATR (`ASIA_SL_ATR`), Early Exit = an M15 close back inside the range, TP1 1R (stop to break-even), TP2 2R (the tracked target), TP3 3R or the next liquidity. Goes through the same cost check, one-signal-per-market lock and ENTER/WAIT/IGNORE options as the IFVG signal. The DXY filter is not used (no feed). `ASIA_BREAKOUT=0` turns it off. All numbers are starting hypotheses: measure it with `python journal.py profile` (profile `asia`) before trusting it.

## Optional second data source: Twelve Data (US100 / US30)
Set `TWELVEDATA_API_KEY` (your own free key, never commit it) and US100 / US30 get `twelvedata:NDX` / `twelvedata:DJI` as a fallback after Yahoo fails (override names with `TWELVEDATA_SYMBOL_US100` / `TWELVEDATA_SYMBOL_US30`). The symbols and the free plan's coverage and request limits are NOT verified: check them on twelvedata.com first. It is a cash index, so its price differs from your broker and from the futures: run `calc_offset.py`. Without a key nothing changes.

## Arabic-only alerts
Arabic is OPT-IN: `ALERT_LANG=ar` (the default is English, `ALERT_LANG=en`). Notification titles, bodies, reasons, trade plan, confluence block, gate reasons and the ENTER/WAIT/IGNORE buttons (دخول / انتظار / تجاهل) are Arabic, and every alert ends with a short Arabic explanation (what it means and what to do). Tapping a notification opens the whole alert with its explanation as a text file (`alert_texts/`, newest 40 kept; needs `termux-open`). The spoken label uses `termux-tts-speak -l ar` (it needs an Arabic voice installed on the phone). Terminal stage lines and the market report stay as they were.

## Trades report (`daily_report.py`)
Every `TRADES_REPORT_MINUTES` (default 30, 0 = off) the bot prints an Arabic report: open signals (entered or waiting for the entry price, with the floating P/L in R), signals closed today, and the last 7 days (trades, wins / losses, net R). The same text updates ONE silent notification (tap = the whole report). `RISK_USD` (the money you risk per trade) adds approximate dollar amounts. On demand: `python daily_report.py`. These are the bot's followed signals, not your MT5 account; R is a unit of risk, and past results do not guarantee the future.

## Arabic on the Termux screen
Termux draws Arabic reversed and unjoined (a terminal limit; notifications are fine). `termfix.py` shapes Arabic text for the SCREEN only when `arabic-reshaper` and `python-bidi` are installed (`pip install arabic-reshaper python-bidi`); `ALERT_TERMINAL_BIDI=0` turns it off. The stage lines (STAGE ...) are screen-only and are always English. Notifications and the tap-to-open text are never shaped.

## Entry-zones report and setup quality (information only)
`zones_report.py` keeps the latest live setups (sweep -> MSS -> FVG/OB zone) per market and every `ZONES_REPORT_MINUTES` (default 30; 0 = off) prints and phones ONE replaced silent notification listing the zones near price. Each is graded STRONG / MEDIUM / WEAK from 5 checks (sweep, MSS with displacement, fresh zone, price in/near the zone, H1 agrees) with what is missing. The grade counts conditions; it is not a win probability and never a signal. No external AI is called (it would need a paid API).

## GBPUSD and USDJPY
Added to the default symbols (Yahoo `GBPUSD=X`, `USDJPY=X`), forex profile (H4/H1 bias, M15 confirmation), swing and scalp strategies, news currencies and the 17:00 New York FX day. GBPUSD also gets the dollar-context line. Specs in `markets.json` are unverified until you fill them from MT5. Remember: correlated pairs (EURUSD / GBPUSD) are one risk, not two. Remove them with `SYMBOLS=BTCUSD,XAUUSD,US100,US30,EURUSD,GBPJPY`.

## Stop Loss Engine (`stop_engine.py`, signals only)
Pure, typed functions: `hard_sl`, `early_invalidation`, `adjusted_lot_size`, `net_rr`, `breakeven_level` / `should_move_to_breakeven` and `plan()` that combines them. Anchor = sweep / pre-displacement swing extreme (never a zone edge); buffer = ATR multiple per asset class (forex majors 0.5, JPY crosses / gold / indices / crypto 0.7) + the spread; Hard SL alone sizes the lot (rounded down, risk capped at 2%); sweep + HTF = 100% risk, otherwise 50% with the same wide stop; net R:R to TP1 below 1:2 = "UNBALANCED RISK"; spread spike, structure too far, anchor on the zone edge or a lot below the minimum = REJECTED. Break-even is advice (entry + cost at TP1 or 1.5R); the bot never moves an order. It is a standalone, tested module: the live alerts still use the existing structural stop in `flip_ifvg.py` (0.5 ATR) until you decide to switch them over.

## Fibonacci golden zone (mandatory) and wider structural stop
- `forex` and `golden` profiles now REQUIRE the entry to sit in the golden zone of the latest M15 leg: **50% (the last test of the midpoint) to 79%**, in the trade's direction (`golden_lo` / `golden_hi` in `selective.py`). Other profiles still only show the `Fib:` line.
- Every `selective` stop is now structural (`structural_stop=True`): behind the farthest of the zone, the retest extreme and (reversal) the sweep extreme, plus the asset-class ATR buffer and the spread (`stop_engine.py`); never tighter than before. The quality / cost score is still judged on the old tight geometry so the wider stop does not make a setup look better. The ceiling for "stop too wide" is the asset class limit (4-4.5 M15 ATR). Expect fewer but better-protected signals. The setup also carries `early_exit` (zone edge: a full M15 close beyond it) and `risk_scale` (1.0 with a sweep and the HTF, 0.5 otherwise).
- Opt out per run: `make_config(..., structural_stop=False)` / `require_fib=False` (tests do).

## Displacement engine (`displacement_engine.py`, signals only, standalone)
A 4-state machine (IDLE -> IMPULSE -> RETEST -> COOLDOWN) for liquidity sweeps and momentum displacement on closed bars: HTF (H1) liquidity pools and EMA50 bias from previously closed bars only, LTF (M15) displacement (body >= 60% of the range, range >= 1.2 ATR, volume >= 1.3 x SMA20[1], an unfilled 3-candle FVG), expansion breakout (close beyond the level by 0.15 ATR, with the bias) or sweep reversal (wick beyond the pool, close back inside; against the bias it is flagged `counter_trend`, risk 50%). Hunting only in the New York killzones 02:00-05:00 and 08:00-11:00. Anti-chase 1.2 ATR, max 16 bars, two closes beyond the invalidation level. Plan: entry = confirmation close, Hard SL = retest extreme -/+ 0.5 ATR, TP1/TP2/TP3 = 1R/2R/3R, plus an early-invalidation alert. Every transition (SETUP, RETEST, CONFIRMED, INVALIDATED, MISSED) is a JSON event and a log line; the same bar is never processed twice. All thresholds are in `Config`. It is NOT wired into the live loop yet and has not been measured on real data. Volume is required by default: feeds without volume produce no signals (`volume_required=False` to relax).

### Displacement engine is now live in the alerts
`displacement_alerts.py` runs one engine per market inside `track_setups` (`DISPLACEMENT=0` turns it off). Alerts: DISP_SETUP, DISP_RETEST, DISP_SIGNAL (CONFIRMED ENTRY with the plan), DISP_INVALIDATED; MISSED only prints on screen. On start it silently replays the last 120 M15 bars and announces only the newest bar. Feeds without volume (Yahoo FX) skip the volume filter and the alert says so. These signals are alert-only: they are not opened in the signal store, so the trades report and the tracker do not count them.

## Skills as bot commands (information only, no external AI)
- `python doctor.py`: why is something missing? Checks the code version, a `SYMBOLS` / `ALERT_LANG` override in the shortcut / `.bashrc` / `.profile`, Termux:API, the Twelve Data key (never printed), `BALANCE`.
- `python review.py [profile|symbol|session|side]`: performance review from the journal: trades, R, average R, win rate and a verdict per group; under 30 trades = "too early". Displacement alerts are alert-only and not in the journal.
- Lot size in the displacement SIGNAL: set `BALANCE` (and optionally `RISK_PCT`, max 2%); the specs of the symbol must be filled in `markets.json` (`python set_spec.py`). 50% risk against the H1 bias. Without them the alert says exactly what is missing.

## Three alert-only detectors (`session_alerts.py`)
All closed candles, no orders, English alerts, one pass per closed bar. Switches: `SESSION_ALERTS=0` (all), `SCALPER=0`, `SMC_PRIME=0`, `PULSE=0`. Every threshold is in `session_alerts.Config`.
- **ICT Session Scalper** (M5, 10:00-11:00 New York): a sweep of the session range / a swing, then a BOS, then an FVG inside the impulse. Entry = FVG midpoint (`entry_mode="edge"` for the boundary), SL behind the sweep extreme + the asset-class ATR buffer, TP1 = the nearest opposing liquidity (rejected if R:R < 1:2), TP2 = the next pool or 3R. One signal per direction per day; INVALIDATED when a candle closes through the whole FVG, MISSED when the window ends untouched.
- **SMC Prime** (M15 + the H1 trend): needs 2+ of {liquidity sweep, CHoCH/BOS, price in an untested order block} AND the H1 trend. Entry = the OB edge, SL behind the sweep / OB extreme + ATR buffer, TP1 = 2R (stop to break-even), TP2 = the next H1 liquidity (or 3R), invalidation = a full M15 close beyond the OB.
- **Order Flow Pulse (ESTIMATE)** (M5): volume >= 1.8 x SMA20[1] and body >= 60% of the range. It is an estimate from candle volume, not real order flow, and feeds without volume (Yahoo FX) produce nothing. SL beyond the pulse candle (`pulse_sl_mode="mid"` for its midpoint), TP = an ATR multiple (never below 1R / 2R), invalidated by the next candle (engulfing or back inside the previous bar). A pulse in the same direction within 3 bars adds a "confirms" line to the other two alerts. Cooldown 6 bars.
Pending scalper / pulse checks are lost on restart. Not measured on real data; the alerts are not in the journal.

### Session detectors: persistence, measurement, no-volume feeds
- **Restart-safe:** pending scalper setups, sent keys and pulse cooldowns are saved in `session_state.json` (folder `SESSION_DIR`, default the project folder).
- **Measured:** `session_tracker.py` follows every SIGNAL of the three detectors on closed M5 bars (entry touch for limit entries, then stop = -1R or TP1 = +R:R; both in one bar = the stop first; unfilled after 4 h = not counted). Results go to `session_results.csv` and a `RESULT: ...` line appears on the screen. `python review.py` prints them per detector with the 30-trade rule. It is an approximation from M5 candles (no ticks, no spread).
- **No volume (Yahoo FX):** Order Flow Pulse falls back to a candle-range spike (>= 1.8x the 20-bar average) and says "range proxy" in the alert. `pulse_range_proxy=False` turns the fallback off.

### Zones report sound
The entry-zones notification is sent only when there are zones, and silently (`--alert-once`); `ZONES_SOUND=1` allows the sound. "No ready zones" is printed on the screen only.


## Kenan Trader AI v2 (branch `kenan-v2`) — signals only, never executes trades
- Six markets, each independent: XAUUSD, NAS100 (US100), US30, BTCUSD, USDJPY, GBPUSD. H4/H1 = context, **M15 = the only entry timeframe**.
- Mandatory chain: HTF context → liquidity → sweep → CHoCH/MSS → displacement → FVG/OB → retest → closed M15 confirmation → room + R:R ≥ 1:2 → spread/news/session filters. Quality Score ≥ 80/100 (a missing mandatory condition is never compensated; it is not a win probability).
- Levels: SL behind the structural invalidation + ATR/spread buffer; TP1 = 1R (move to break-even by hand), TP2 = 2R. `session_engine.py` holds the per-market session table (DST aware).
- One active signal per market (`signal_store` + `signal_manager.py`; claims survive restarts; `bot.lock` stops a second copy of the bot).
- Telegram: full "KENAN TRADER AI" message for signals (`telegram_alerts.py`); preparatory alerts are sent silently and labelled "NOT an entry signal". `TELEGRAM_FORMAT=classic` keeps the old text.
- Specs/spread are entered by hand (`markets.json`, `set_spec.py`, `SPREAD_<SYMBOL>=...`): MT5 data is not available on Android. Data: Yahoo/Binance/Twelve Data.
- `python review.py [symbol|session|side|score]`: win rate, TP1/TP2 hit, SL rate, avg R, expectancy, PF, max drawdown, losing streak. Fewer than 30 trades = too early; forward testing only; no profit is guaranteed.
- `KENAN_V2=0` restores the old behaviour.

- SMC Prime, ICT Session Scalper and Order Flow Pulse alerts are ON by default (alert-only, session table + one signal per market apply). Signal classes play the tone; switch off with SMC_PRIME=0 / SCALPER=0 / PULSE=0. Pulse is a volume estimate, not real order flow.

- The trades report now has a block for SMC Prime / ICT Session Scalper / Order Flow Pulse: signals today, in trade, waiting for entry, closed today (W/L, R). Approximate (closed M5 bars), alert-only, not your real MT5 account.

- SMC Prime / Scalper / Pulse alerts are no longer blocked by the main strategy's active signal or by each other (they de-duplicate per zone and are tracked separately); the displacement alerts still obey one-signal-per-market.

- SMC Prime / Scalper / Pulse alerts work on every scanned market (also EURUSD, GBPJPY, DAX40 when added to SYMBOLS) and are not limited by the main strategy session table.

- Default scan list: the six Kenan markets (main strategy) plus EURUSD, GBPJPY, DAX40 (only the SMC Prime / Scalper / Pulse alerts apply there). Use SYMBOLS=... to change it.

- Conflict check (`conflict_check.py`): an SMC Prime / Scalper / Pulse signal against the H1 trend or with an opposing entry zone on the way to TP1 is still shown but carries a "CONFLICT" warning; Pulse always carries the "estimate" note. Information only.

## Unified Trade Confirmation Engine (`unified_engine.py`, signals only)
- The ONLY place that issues CONFIRMED BUY / CONFIRMED SELL. Hierarchy: Level 1 SMC Prime = structure & direction (35), Level 2 ICT Session Scalper = liquidity & entry timing (35), Level 3 Order Flow Pulse = momentum (30, built from candle volume/range, NOT real order flow).
- Order of decision: any direction conflict = NO TRADE whatever the score; the six mandatory conditions (liquidity sweep, CHoCH/MSS, displacement, FVG/OB, retest, closed M15 confirmation) come from the main SELECTIVE chain and are never replaced by points; then Level 1, 2, 3 must each confirm; then score >= 80 (weight x 3 objective checks per module; counts conditions, not a win probability). Each module may answer WAIT.
- Only closed candles (a vote on an unfinished candle is refused), fresh votes (SMC 3 h, Scalper 2 h, Pulse 1 h, main 6 h) and a non-lagging data feed count.
- ONE confirmation per main signal id, kept across restarts (`unified_state.json`). It is valid `UNIFIED_VALID_MIN` minutes (default 90), then EXPIRED; it is CANCELLED when a full M15 candle closes beyond its invalidation level or a module turns against it.
- The main SELECTIVE chain and the three modules no longer alert with a tone by themselves: the main chain shows as a CANDIDATE (screen only) and the modules as silent information. `UNIFIED=0` restores the old behaviour; `UNIFIED_QUIET_MODULES=0` gives the module tones back.
- Run: the bot does it by itself (`ICT-Alerts`). Board: `python unified_board.py`. Default risk text 0.5% (`RISK_PERCENT`).
- Seven markets: XAUUSD, US100, US30, BTCUSD, GBPUSD, USDJPY, EURUSD. No backtest or forward test has been done: no success rate is claimed.

- Fibonacci (50-79% golden zone of the latest M15 leg) is a condition of the unified confirmation: all three modules must have their entry inside it. It may be WAIVED only on a strong confirmation: every module check passed (score 100), H4 and H1 both agree, main chain score 90+ and R:R >= 1:2; the alert then says "Fibonacci: WAIVED ...". A conflict or a missing mandatory condition is never waived. FIB_GATE=0 switches the condition off, FIB_WAIVER=0 switches the waiver off, FIB_LO / FIB_HI change the zone.

## Professional Trade Analysis Engine (`trade_analysis.py`, signals only)
- A fourth, independent brain. It does not change SMC Prime, Order Flow Pulse or ICT Session Scalper: it re-reads CLOSED H4 / H1 (direction, liquidity) and M15 (entry confirmation) candles of the same feed and the same offsets, with SMA/EMA 50 and 200, RSI, Bollinger Bands, MACD, support/resistance, Fibonacci and market structure, plus the main chain's sweep / CHoCH-MSS / FVG-OB / retest / M15-confirmation facts.
- Confidence Score /100: trend 20, M15 entry 15, liquidity+zone 15, momentum 15, location 10, room before the opposing S/R 15, Fibonacci 10. Minimum `ANALYSIS_MIN` (80). It counts conditions, it is not a win probability.
- It is the LAST gate of a unified confirmation: no final signal when the data is incomplete (M15 60+, H1 210+ for the 200 averages, H4 60+ closed candles) or stale, when the score is below 80, when R:R to TP2 is below 1:2, or when REAL order flow is against the trade. Then the decision stays WAIT and is re-checked on the next scan.
- Plan in the alert: BUY/SELL, entry, stop (the main chain's structural stop, never tightened), TP1 (1R), TP2, TP3 (next support/resistance beyond TP2, else a labelled 3R extension), R:R, reasons, cautions, a rating of each strategy (ALIGNED / AGAINST), cancellation conditions.
- Order Flow is used only when real data is supplied; the free feeds have none, so it is reported "unavailable" and earns no points. Nothing is invented.
- `ANALYSIS=0` switches the engine off (the unified engine then works as before). Voice (text-to-speech) is spoken for SMC Prime alerts only.

- Order Flow Pulse, ICT Session Scalper and SMC Prime keep their own notification, tone and vibration (voice: SMC Prime only). The alert says the final CONFIRMED BUY / SELL comes only from the unified engine. UNIFIED_QUIET_MODULES=1 makes them silent information.

## GOLD STRICT profile (`gold_strict.py`, opt-in, XAUUSD only, signals only)
- Off by default. `GOLD_STRICT=1` adds, to the unified confirmation of XAUUSD: Jordan-time kill zones (London 10:00-13:00, New York 16:00-19:00), limit-entry levels at 50% and 61.8% of the setup's FVG, the structural stop (never tightened; wider than `GOLD_MAX_SL_PIPS`=15 pips = no signal), R:R to TP2 of at least 1:`GOLD_MIN_RR` (5), lot = balance x `GOLD_RISK_PCT` (1.0%) / (pips x 10), TP1 1:2 (close half by hand, stop to break-even), TP2 1:5 for the rest.
- It cannot remove drawdown and promises no win rate. The bot never closes, moves or places an order: partial close and break-even are suggestions you carry out in MT5.

- The main SELECTIVE signal keeps its own notification and tone again (`MAIN_ALERT=1`, default); the unified CONFIRMED BUY / SELL (three modules + analysis 80/100) comes on top of it. `MAIN_ALERT=0` makes the main signal a silent candidate again.

- Alerts no longer tell you to use a limit order: the entry level is shown as a level only (how you enter in MT5 is up to you). The trackers still simulate a fill when price reaches the level.

## Shadow score (MASTER DIRECTIVE weights, information only)
`shadow_score.py` computes a second score next to the live unified score, with the directive weights: H4/H1 trend 20, liquidity 20,
BOS/CHoCH 15, FVG/OB 15, M15 confirmation 15, order flow 10 (estimate = max 5, labelled), session + spread 5. Data that is not available is
left out of the score (never counted as negative); an opposite module or a missing mandatory condition is a VETO. It never changes a live
decision, alert or tone. Every change is logged to `shadow_scores.jsonl` and `python unified_board.py` shows both scores, why each market is
WAIT, data freshness and the shadow comparison. Switch off: `SHADOW_SCORE=0`. Not a profit or win-rate claim.

## H1 gate for the three modules (Phase 2)
A module vote (SMC Prime, ICT Session Scalper, Order Flow Pulse) recorded against the H1 trend no longer counts as a confirmation in the
unified engine: the level stays WAIT and the board says "its SELL is against the H1 trend up". The module's own alert still goes out with
the existing CONFLICT warning. An unknown H1 trend is not a conflict. This only makes the confirmation stricter. Switch off: `HTF_MODULE_GATE=0`.

## Phases 3-7 of the MASTER DIRECTIVE (all signals only, none measured live yet)
- **Volatility engine** (`volatility_engine.py`): ATR regime (low / normal / high / extreme), abnormal last candle (range > 3 x ATR), spread against the
  stop distance, dynamic stop-distance advice. Inside the Professional Trade Analysis gate: extreme regime, abnormal candle or a known wide spread
  = no confirmation; unknown spread is a note, not a veto. Off: `VOLATILITY_GATE=0`.
- **Correlation engine** (`correlation_engine.py`): US100/US30/DAX40/BTC, EURUSD/GBPUSD/USDJPY/XAUUSD, GBPJPY pairs are one risk. A second confirmation with
  the same risk as an ACTIVE one waits with the reason. The pair table is ASSUMED (general market structure), not measured; `measured()` checks it from
  candles. Off: `CORR_GATE=0`.
- **Lifecycle** (`lifecycle.py`): WAIT, CONFIRMED, WARNING, INVALIDATED, EXPIRED, LOSS, TP_HIT. Terminal states are final: a second result or loss for
  the same signal is refused. A WARNING (once) is sent when a module goes against the H1 trend after confirmation.
- **Journal reports**: `python journal.py day|week|month` and `python journal.py compare` (market, strategy, session, score band; win rate, PF, max DD,
  avg R, expectancy). Journal rows now include `score`. Unfilled signals are not counted. `recommendations()` only SUGGESTS (30+ trades needed), never applies.
- **Board**: recent results and performance from the journal.
- **Backtest** (`backtest_tools.py`): `SPREAD=0.3 COMMISSION=0 SLIPPAGE=0.1 python backtest.py XAUUSD 30` prints before / after costs, in-sample vs
  out-of-sample and walk-forward windows. Costs are in price units. Few trades = "too few to judge". No result predicts the future.

## Merged design (no duplicate files): SETUP, ACTIVE_BE, cooldown, threshold 85, per-model Fibonacci
- **Threshold**: a unified SIGNAL needs a score of at least **85** (was 80; `UNIFIED_MIN=80` goes back). A score of 70 to below the threshold is **SETUP**: shown in
  `python unified_board.py` only, nothing is sent, no tone.
- **Lifecycle** (`lifecycle.py`): WAIT, SETUP, CONFIRMED, WARNING, ACTIVE_BE (TP1 reached, stop moved to break-even by you; `unified_engine.mark_break_even`), then
  INVALIDATED / EXPIRED / LOSS / TP_HIT (final). Nothing moves the stop automatically.
- **Cooldown**: after INVALIDATED, LOSS or TP_HIT a market rests 60 min (`UNIFIED_COOLDOWN_MIN`); the board shows the minutes left.
- **One scoring function** (`shadow_score.calculate_trade_score`) with facts from `build_evaluation`, run in the shadow with a third weight scheme (H1 25, sweep 20,
  displacement + BOS 20, zone + retest + confirmation 20, Fib 10 + liquidity room 5). Unknown facts (e.g. liquidity room has no data source yet) are left out, never negative.
  The board prints it as information only.
- **Fibonacci per model** (`selective.evaluate_fibonacci`): SMC_PRIME keeps the golden zone 50-79%; IFVG needs the entry inside the inverted gap and a flexible 30-90%
  retracement (`IFVG_FIB_LO/HI`, an assumption). It is used for events tagged `model="IFVG"`; the Scalper stays on the SMC rule until you approve a change.

## One trade, analysis alerts, SETUP kept
- Only the unified **CONFIRMED BUY/SELL** is an entry signal. The individual alerts (SMC Prime, ICT Session Scalper, Order Flow Pulse) keep their tones and
  notifications but are worded as **ANALYSIS** ("Reference level", "not a pending order and not an entry instruction").
- **SETUP** (score 70 to below 85, main-chain signal present) is kept: one watch alert per main signal, with a notification and tone, listing what is missing
  and ending "Do not place any order from this message". It is not tracked as a trade and not counted as a signal.

## Late scans no longer kill a valid setup ("confirmation candle is too old")
The confirmation candle had to be closed less than `max_signal_age` seconds ago (180 s, 420 s for forex/swing): a phone that scanned 4 minutes late lost the trade.
Now a candle up to `CONFIRM_MAX_AGE_BARS` bars old (default 1 entry-timeframe bar, because a newer candle closes every bar) is accepted when ALL of these hold on the
last closed M5 price: the stop / invalidation is not broken, the price is not more than half a risk away from the entry on the wrong side, and it has not run more than
30% of the way to TP1 (no chasing). Otherwise the reason is printed ("the confirmation candle closed N min ago and ..."). `CONFIRM_MAX_AGE_BARS=0` restores the old strict rule.
The setup carries `late_confirmation_s`. Technical stage lines (`STAGE ...`, SELECTIVE WAIT reasons) are also written to `bot_debug.log` (rotating, `BOT_DEBUG_LOG`); Telegram
only gets clean signals. A window of 2 bars was asked for, but a 2-bar-old latest candle would mean the feed is missing candles, so the default is 1 (raise with the variable).

## Daily loss circuit breaker and Pine Script (signals only)
- `daily_guard.py`: when the finished trades of today (UTC day) lose `DAILY_MAX_LOSS_PCT` (default 3%) of the account (net R x `RISK_PERCENT`), the bot stops NEW confirmed
  signals and setups for the rest of the day and tells you once. It never closes or cancels anything. It only knows finished journal trades, not floating P/L or real MT5 equity.
  The board shows "Daily guard". Off: `DAILY_GUARD=0`.
- `pine/smart_trend_continuation.pine`: TradingView v5 strategy for a VISUAL backtest of Smart Trend Continuation (4H SuperTrend + EMA200, 15m Stoch RSI pullback, volume,
  session/weekend filter, ATR stop, TP1 1R then break-even, final target >= 2R, 3% daily drawdown breaker). Not compiled by the author: paste it in TradingView and send the
  error text if there is one. It places no real orders.

## Three extra strategies (SHADOW ONLY, `trend_strategies.py`)
Logged to `strategy_shadow.jsonl` for comparison; they never send an alert and never change a confirmation. Summary: `python trend_strategies.py`.
1. **Smart Trend Continuation**: 4H SuperTrend + EMA200 (needs 210 closed H4 bars, else no verdict), 15m Stochastic RSI leaving <20 / >80 with a K/D cross, volume >= 1x its 20-bar average.
2. **Volume Breakout**: Bollinger bandwidth squeeze (lowest 20% of the last 100 and clearly below the median), then a CLOSED candle outside the band with volume > 2x average.
   No volume data = no signal (never guessed).
3. **VWAP Mean Reversion**: today's M5 bars, previous bar closed beyond VWAP +/- 2 SD (and more than 1 ATR away), last closed bar reverses back inside; target VWAP.
4. **CRT (Candle Range Theory)**: candle 1 = the previous closed H4 candle (the range, at least 0.5 x H4 ATR); candle 2 = the last closed H4 candle whose wick passed one end of that range by no more than 1.5 H4 ATR and which CLOSED back inside it (a close beyond the other end is a breakout, not CRT). Entry candle = the FIRST closed M15 candle after candle 2 closed that closes in the opposite direction of the sweep and beyond the previous M15 high/low, emitted only while it is the latest candle. Stop = the swept extreme +/- 0.5 M15 ATR, TP1 = 1R, TP2 = the other end of candle 1; vetoed if R:R is under 1:2, price is already past the range midpoint (chasing), or outside the liquid session. Shadow only: logged, tracked and shown as `[MARKET ANALYSIS] [ANALYSIS ONLY]` when it passes every veto; it never confirms or vetoes a unified signal. The entry-candle rule is an assumption of this project, not a measured edge.
5. **VP (Volume Profile)**: POC / VAH / VAL (70% value area) from the 96 closed M15 bars before the last two (each bar's volume spread over the price bins of its range). The previous M15 bar closed outside the value area and the last closed M15 bar closed back inside with a reversal body: idea back to the POC (TP2). Stop = extreme of those two bars +/- 0.5 M15 ATR, TP1 = 1R, vetoed under 1:2 or outside the liquid session. No volume data = no verdict. Feeds that only have candle volume give an approximate profile (not real tick or order-flow volume). Shadow only, analysis alert (own notification sound and vibration pattern, class `VP_ANALYSIS`; CRT uses `CRT_ANALYSIS`) when it passes every veto, never confirms or vetoes a unified signal; the rule is an assumption of this project, not a measured edge.
   **CRT and VP alerts are on** (own notification, tone, vibration and Telegram; `CRT_VP_ALERTS=0` mutes them). **CRT and VP in the unified view:** the latest un-vetoed idea (CRT up to 2 h, VP up to 1 h old) is shown as one information line (`aligned` / `AGAINST`) in the UNIFIED CONFIRMED alert, the market watch and `python unified_board.py`. Not counted in the score, cannot confirm or veto (same role as Order Flow Pulse).
All: ATR stop (1.5 x ATR), TP1 = 1R, TP2 >= 2R, R:R below 2 and the liquid-session filter are recorded as vetoes. Off: `TREND_STRATEGIES=0`.
Outcomes of these shadow setups are NOT tracked yet, so there is no win-rate figure: that must be measured before any of them is allowed to influence the unified signal.

## ICT concept features (SHADOW ONLY, `concept_features.py`)
Measured on top of `structure.py` (no new signal, no alert, no change to a confirmation); snapshots go to `concepts_shadow.jsonl` once per market and M15 bar.
- **Daily bias** from the last two CLOSED daily candles (close beyond the previous high/low, or a decisive body in the top / bottom third).
- **FVG**: fill % (deepest penetration), midpoint (CE), size / ATR strength, fresh / partially filled / filled.
- **Order block**: fresh / mitigated / broken and the push away from it in ATR; **breaker** (an OB that failed and flipped polarity, already produced by `structure.order_blocks`,
  not traded by SELECTIVE); **FVG + OB overlap** as confluence. Zone quality 0-100 = freshness 35 + strength 30 + overlap 25 + CE untouched 10.
- **Sweep quality** 0-100: depth in a sane range, close back inside, displacement away within 3 bars, major level (previous day / week / Asia). A wick deeper than 1.5 ATR is flagged as a breakout risk.
All thresholds are assumptions of this project, not measured edges. The 8 candlestick patterns and the "3 FVG types" of the TikTok account are NOT implemented: that content could not be
read and nothing was invented. Next step before any of this may count: compare the logged features with real outcomes (before / after) and decide.
Off: `CONCEPT_FEATURES=0`.

## Promotion of the shadow strategies and concepts (step 1: analysis alerts + display + measurement; confirmation rules unchanged)
- The three extra strategies now send a **STRATEGY ANALYSIS** alert (class `TREND_ANALYSIS`, notification + vibration, not an entry signal, no spoken voice, Telegram labelled "NOT an entry signal")
  when a setup passes every veto (R:R >= 2, liquid session, volume) and is fresh (< 30 min). Silent while the daily loss limit is reached. Off: `STRATEGY_ALERTS=0`.
- Every un-vetoed shadow setup is **measured**: closed M5 candles after the signal candle decide TP1 first (+1R) or stop first (-1R); both in one candle counts as the stop; 48 h
  without either = expired. Costs and the part after TP1 are not modelled. `python trend_strategies.py` prints setups, vetoed, passed, TP1-before-stop rate with the sample size, and
  warns below 30 resolved. Files: `strategy_shadow.jsonl`, `strategy_outcomes.jsonl`.
- The unified CONFIRMED alert and `python unified_board.py` show a **Concepts** line (daily bias and whether it agrees with the trade, best zone quality, sweep quality) from the last 30 min
  of snapshots. Information only: it blocks nothing.
- NOT promoted into the confirmation conditions or the score: that needs the measured outcomes above first.

## Unified Signal Confirmation & false-entry prevention
Only the unified `[UNIFIED CONFIRMED BUY]` / `[UNIFIED CONFIRMED SELL]` alert is an entry signal. Everything else is analysis.
- States: ANALYSIS (`[ANALYSIS ONLY] Not an entry instruction.`), WAITING (`[WAITING FOR CONFIRMATION]`, `Missing conditions: ...`), CONFIRMED, INVALIDATED (`[SETUP INVALIDATED]`, `Reason: ...`).
- Hard blocks in `unified_engine.decide()` (no score or waiver can override): the six mandatory structural conditions; H4 vs H1 disagreement; a side against H1 or H4 (countertrend); M15 structure against the side; **Fibonacci leg conflict** (latest M15 impulse leg opposite to the side stays WAITING until a leg in the trade direction forms). Switches: `HTF_STRICT`, `FIB_LEG_STRICT` (default on).
- Invalidation: a full M15 close beyond the setup's invalidation level cancels a PENDING setup too; its id is stored in `invalid` and can never be confirmed later. Zone invalidation is separate from the hard stop.
- Live threshold stays 85 (`UNIFIED_MIN`). Decision trace per market goes to `bot_debug.log`. Tests: `test_unified_confirm.py`.

## Master Direction Engine (one market, one direction)
`unified_engine.decide()` now also returns the central market direction: BULLISH / BEARISH (H4 and H1 agree), NEUTRAL, CONFLICTED (H4 vs H1 or strategies disagree) or WAITING FOR CONFIRMATION. Strategies are evidence providers: their opinions that disagree with the bias are kept in `disagree` and the log, never deleted, and none can set or override the direction.
- One active confirmed signal per market: while it lives, any other setup (the opposite side above all) is blocked. A reversal needs the old signal cancelled (M15 close beyond its invalidation), the cooldown, and a full new confirmation.
- Message classes: `[UNIFIED CONFIRMED BUY/SELL]` (actionable, includes H4/H1/M15 lines, zone, hard SL, TP1, TP2, RR, score, time), `[MARKET ANALYSIS]`, `[WAITING FOR CONFIRMATION]`, `[STRATEGY CONFLICT] [NO TRADE]` (with notification and tone, once per disagreement per 3 h), `[SETUP INVALIDATED]`.
- Central decision log: `unified_decisions.jsonl` (one JSON line per market when the picture changes; override with `UNIFIED_LOG_FILE`). Tests: `test_master_direction.py`.

## Module alerts against the direction (light information)
A module SIGNAL (SMC Prime, Order Flow Pulse, ICT Session Scalper) that goes against the central H4/H1 direction, or against another live module on the same market, is not deleted: it is delivered as light information (`[MARKET ANALYSIS] COUNTERTREND - NOT an entry`, low priority, no vibration or entry sound). `unified_engine.module_conflict()` decides; consistent alerts keep their normal tone.

## Dry-run validation (signals only)
The bot has no order-execution code at all (no MT5 order calls, no pending orders). To validate on live data, run `python ict_alerts.py` for a few hours, then `python validation_report.py 24` (hours back). It prints counts: analyzed / rejected setups, conflicts, confirmed BUY / SELL, duplicate confirmations blocked, module alerts downgraded, errors in `bot_debug.log`, and the main reasons for no entry. Counts of a short test say nothing about accuracy or profit.

## Strict signal validation (3 Dec)
- **Liquidity sweep is mandatory** for every main-chain entry in every profile (`REQUIRE_SWEEP=0` switches it off); the unified engine also treats it as a mandatory condition no score replaces.
- **Freshness**: the confirmation candle may be at most 420 s old (`max_signal_age`). `CONFIRM_MAX_AGE_BARS` default is now 0 (the late-scan window of 1 bar is opt-in). The unified engine also refuses a NEW confirmation whose M15 confirmation candle closed more than `CONFIRM_FRESH_S` (default 420) seconds ago: an expired setup is never issued as a new entry; it needs a new valid setup. Already-sent confirmations are not re-issued.
- **Quality threshold 80** (`UNIFIED_MIN`; was 85). Mandatory conditions are never compensated.
- **Net R:R**: the reward to TP2 minus the spread over the risk plus the spread must be at least `MIN_NET_RR` (default 2).
- **MAIN CHAIN SIGNAL** is now `[MARKET ANALYSIS] MAIN CHAIN ANALYSIS - NOT an entry` (light, no entry tone): only `[UNIFIED CONFIRMED BUY/SELL]` is actionable.
- Tests: `test_strict_validation.py` (includes the XAUUSD example: 627 s vs 420 s, score 75, no sweep = rejected).

## Gold watch (closer monitoring, analysis only)
`unified_engine.gold_watch()` sends a `[MARKET ANALYSIS] XAUUSD WATCH` notification with tone every `GOLD_WATCH_MIN` minutes (default 15) and immediately (at most every 5 min) when the picture changes, inside `GOLD_WATCH_HOURS` (UTC, default `7-20`). It shows direction (H4/H1), strategy opinions, score, what is missing, and, when a setup is live, the zone to watch, hard SL, invalidation, TP1 and TP2 as analysis levels. Never an entry: only `[UNIFIED CONFIRMED BUY/SELL]` is. Switches: `GOLD_WATCH=0`, `GOLD_WATCH_MARKETS` (default `XAUUSD,NAS100,US30,BTCUSD`).

**Intense gold watch (one day):** on the date in `GOLD_INTENSE_DATE` (default `2026-12-04`, Amman date; empty = off) `gold_watch` ignores the hours window, sends every 5 minutes (any change within 1 minute), lists SMC Prime, ICT Session Scalper and Order Flow Pulse each time, and ends by itself at midnight.

## Order Flow Pulse authority (activity analysis only)
Order Flow Pulse (an estimate from candle volume / range, never real order flow) can no longer set a direction, confirm or cancel a trade.
- Its alert is `[ORDER FLOW PULSE - ACTIVITY ANALYSIS]` (activity, relative volume, candle body, momentum, market structure, HTF alignment, liquidity sweep, status SUPPORTIVE / CONFLICTED / NEUTRAL, final decision). No entry, stop or target. Tone and notification are kept. Pulse signals are no longer tracked as trades.
- In the unified engine it is supporting evidence (`PULSE_ROLE`): it is not a level and not mandatory; an agreeing Pulse adds points, a conflicting one costs points (recorded as CONFLICTED) but cannot cancel or create a trade; no Pulse data is left out of the score.
- Direction comes from H4/H1 + the main chain + SMC Prime + the Scalper; mandatory sweep, 420 s freshness and the 80 threshold are unchanged. Tests: `test_pulse_authority.py` (A-E).

## Adaptive learning engine (observe mode by default)
`adaptive_learning_engine.py` records every `[UNIFIED CONFIRMED]` signal with its context (regime, strategy opinions, score, levels) in `adaptive_signals.jsonl` and, when the tracker closes it, its result in R (approximated from the signal's own levels). Only CLOSED signals are ever used.
- Per (strategy x market x regime): profit factor, expectancy (average R), max drawdown, sample size and a 95% lower bound. Regimes: STRONG_BULL, STRONG_BEAR, RANGE, HIGH_VOL, LOW_VOL, REVERSAL, ABNORMAL (read from price action; no news calendar).
- Factors: 1.0 until a key has `ADAPTIVE_MIN_N` (30) closed signals; smoothed toward 1.0; no boost unless the gain is statistically above 0 and the recent half is not negative; bounded `ADAPTIVE_W_MIN..ADAPTIVE_W_MAX` (0.7..1.3). Versions are validated out of sample (70/30 chronological split) and stored in `adaptive_weights.json`; every change is in `adaptive_audit.jsonl`; a version that performs worse after activation is rolled back to the last validated one.
- `ADAPTIVE_MODE=observe` (default): factors are only previewed next to the live score. `ADAPTIVE_MODE=apply`: a VALIDATED active version changes the score only; mandatory conditions, freshness, conflicts and risk filters never depend on it. `ADAPTIVE=0` switches it off.
- Quality bands (calibration labels, not win probabilities): below 70 REJECT, 70-79 WAIT, 80-89 QUALIFIED SETUP, 90+ HIGH CONFLUENCE.
- Report: `python unified_board.py` (adds the summary) or `python adaptive_learning_engine.py`; `python adaptive_learning_engine.py update` re-evaluates. Tests: `test_adaptive.py`.

## Diagnostic report (why is there no confirmed signal?)
`unified_engine.diagnostic_report(market)` / `diagnostic_text()` (also printed by `python unified_board.py`, and in the `bot_debug.log` trace line when a market has no main-chain signal) lists, per market: each strategy's vote with its age, candle and H1 trend; the conditions each strategy DETECTED (with timeframe and candle); the conditions the main SELECTIVE chain ACCEPTED or did not confirm (its last evaluation is stored even when it says WAIT); the exact reason; and data freshness. SMC Prime's "CHoCH/BOS" is now labelled `local structure break (not a confirmed CHoCH/MSS)`: it is a break of the recent 7-bar range after the sweep, while the unified engine needs the main chain's CHoCH/MSS, displacement, retest and a closed M15 confirmation. No confirmation rule was changed.

**'ICT SMC (manage)' notifications are off by default** (market WATCH updates, NO TRADE conflict notice, daily-guard notice, plain unified cancel/warning lines): they stay on the Termux screen only. Entries, SETUP, styled REVERSAL WARNING / TRADE + / RESULT messages and the module alerts keep their notifications and tones. `MANAGE_NOTIFY=1` turns the old behaviour back on.

## Android app (in progress, all free)
Step 1 done: `alert_backend.py` (pluggable delivery; Termux unchanged). Plan: Kotlin app + Chaquopy runs this same bot in a foreground service, native notifications with the same tones/vibrations, ON/OFF switch, signals panel, GitHub Actions builds the APK (sideload, no Google Play). Signals only, no orders.

### Build and install the Android app (free)
1. On GitHub open the repository, tab **Actions**, workflow **Build Android APK**, **Run workflow** on branch `kenan-v2` (also runs when `android/` or a `.py` file changes).
2. When it is green, open the run and download the artifact **KenanTraderAI-debug-apk** (a zip with `app-debug.apk`).
3. On the phone allow installing from the browser/Files app and install it. Open it, allow notifications, tap the battery button and choose "unrestricted", fill the optional fields, tap **تفعيل**.
Stop the Termux copy of the bot first: two copies would double every alert. Signals only; the app never trades.

## Entry plan and observing-only quality checks
The UNIFIED CONFIRMED alert has an **ENTRY PLAN** block: entry window, "do not chase" price (at most `CHASE_ATR` ATR, default 0.5, from the reference and only while the net R:R to TP2 stays at `MIN_NET_RR` or better), risk distance, net R:R at the reference and at the chase limit, and the management steps (TP1 -> break-even by hand, TP2 -> close, early exit beyond the zone). It describes a market order placed by hand; there are no pending orders. A line **Extra quality checks (observing only, nothing is blocked)** reports whether the signal would have failed: premium/discount half of the leg, ABNORMAL regime, or fewer than two level strategies agreeing. `python validation_report.py 24` counts them. They become mandatory only if two weeks of real signals support it.

## Institutional protocol grade (Amman time) — observing only by default

`protocol_grading.py` is a thin layer on top of the existing engines (no second detection engine). On every UNIFIED CONFIRMED signal it adds a **PROTOCOL GRADE** block:
- Kill zones in Amman time: London 10:00–12:00, New York 15:30–18:30 (Asian range 03:00–08:00 is used as a sweep level: Asian high / low, plus PDH / PDL and the structural sweeps already found by `ict_engine`). Outside a kill zone a setup can still be **Grade B** (the session gate of the main chain still blocks closed or illiquid hours).
- Required (all): liquidity sweep, MSS/CHoCH + FVG or OB, H4/H1 alignment, closed M15 and M5 confirmation, right half of the range (45–55% equilibrium is blocked), daily breaker clear.
- Extra (all = **A+**, one missing = **B**, two or more missing = REJECT): inside a kill zone, Asian/PDH/PDL swept, premium/discount confirmed, strong displacement. (A 1:4-target item was removed: the main target is 1:2 so A+ could never be reached with it.)
- Risk: A+ 1.0% (`PROTOCOL_RISK_APLUS`, cap 2), B 0.5% (`PROTOCOL_RISK_B`), halved after a losing trade the same day; lot from `BALANCE` and the verified spec in `markets.json` (never assumed).
- Ladder (14 Dec decision): TP1 1:2 close 50% + stop to break-even by hand, TP2 1:3.5 close 30%, TP3 1:5 close the last 20%. Pure R multiples of the stop. The lifecycle tracker still follows the main chain targets (1R / 2R).
- Breaker: 2 consecutive losses in one Amman day stop new signals (works next to the 3% daily loss guard; the stricter wins).
- Entry is a market order by hand; no pending orders.

Default `PROTOCOL_ENFORCE=0`: the block is shown and counted (`python validation_report.py 24`), nothing is blocked. `PROTOCOL_ENFORCE=1` holds a REJECT back as WAIT. Do not enable it before two weeks of observation. No win rate is promised.

### Agreement counter
Every UNIFIED CONFIRMED alert shows `Systems agreeing: N/M (names) | against: ...`: the voting engines plus the five extra strategies (CRT, Volume Profile, Smart Trend, Volume Breakout, VWAP) that have a recent un-vetoed idea. Information only: it never confirms, blocks or changes the score. A strategy will get a real vote only after its measured shadow results justify it (`python validation_report.py`, strategy outcomes).

### Android app: confirmed-trade tone and plan
A `[UNIFIED CONFIRMED]` entry reaches the app as kind `CONFIRMED`: its own three-note chime (`res/raw/confirmed_trade.wav`, a separate notification channel), a long vibration, and the collapsed notification shows `SYMBOL SIDE | Entry | SL | TP1 | TP2 | Grade | N/M agree`. In the Trades tab the card is gold, labelled "صفقة مؤكدة", with the protocol grade and the systems-agreeing line. Other alerts keep the default tone. (Android keeps a channel's tone: after updating, if the old tone persists, uninstall and reinstall the app.)

### Android app: open and closed trades
The Trades page has three chips: Alerts / Open / Closed. Each trade card shows Entry, SL, TP1, TP2, its state (valid, warning, TP1 reached with the stop at break-even, target hit, stop hit, cancelled, expired), the protocol grade and the systems-agreeing count. "Open" means a confirmed signal the bot is still following (it cannot know whether you entered it by hand in MT5). Closed also lists the last results from the journal with their R. Source: `app_snapshot.record_trades` reading the unified state; nothing is invented. A trade plan is a signal; no trade is guaranteed to succeed.

### Android app: system status and trade details
Home has a "حالة النظام الآن" card: Amman kill zone (or outside), today's loss streak vs the 2-loss breaker, per market the Asian range, the liquidity sweeps found and the newest extra-strategy ideas, and the protocol A+ / B / reject counters. Each trade card has an expandable "تفاصيل التحليل" with the full alert text (checklist, risk / lot, TP ladder, entry plan). Data: `app_snapshot.record_protocol` and the stored alert text.

### M15 + M5 confirmation and the analyst 4/4 view
The main chain now records `confirm_m5` and `confirm_m15` (closed candle of each timeframe agrees with the side; reporting only, no decision changed). The protocol grade requires BOTH (a new required item), and the alert block adds `Analyst 4/4 view`: HTF bias, liquidity sweep, body break + FVG/OB, session + closed M15/M5 confirmation. 4/4 = ENTER, 3/4 = WAIT (names the missing item), less = IGNORE. Information only while `PROTOCOL_ENFORCE=0`.

### Android app: Office tab (14 Dec)
The in-app position-size calculator was removed (the bot still prints the lot in alerts from `BALANCE` and `markets.json`). The Office tab now has a "الدعم الفني والتواصل" card (mail icon, light-blue send button that opens the mail app with a prefilled subject, the address with a Copy button that shows "تم النسخ") and an improved pre-entry checklist (dividers, tinted boxes, readiness counter and bar, reset).

### Android app: merged verdict and chart levels (14 Dec)
Home has "الحكم الآن (دمج كل التنبيهات)": per market the module votes side by side, the score against the unified threshold, and one plain result: ENTER (a confirmed signal that is still valid, with Entry / SL / TP1 / TP2), WAIT (what is missing) or IGNORE (conflict or nothing), copied from the unified engine's own decision record (`app_snapshot.verdicts`). A reading older than 30 minutes is marked stale. The Chart tab draws dashed Entry / SL / TP1 / TP2 lines of the newest open (confirmed, still followed) signal of the selected market.

### Trade card (14 Dec)
In the app each trade card shows a BUY / SELL badge, Grade, status, tap-to-copy Entry / SL / TP1 / TP2 / TP3, the Arabic reasons that triggered it, risk % and lot, and the full analysis. Decisions of 14 Dec: keep the existing confirmation rule (3 of 4 stays information), market orders only (no LIMIT), Grade B allowed outside the kill zones, ladder 1:2 / 1:3.5 / 1:5, Telegram untouched.

### Live ladder follow-up (14 Dec)
`ladder_tracker.py` follows every confirmed signal on the closed M5 candles against the ladder (TP1 1:2, TP2 1:3.5, TP3 1:5). Market orders only: the trade counts as OPEN at the entry from the first candle after the signal (the bot cannot know whether you really entered). One step per candle, the stop counts first when a candle touches both. States: OPEN → TP1_HIT (close 50%, stop to the entry by hand) → TP2_HIT (close 30%) → CLOSED_WIN at TP3, or CLOSED_SL (-1R), or CLOSED_BE when price returns to the entry after TP1 (+1.00R) / TP2 (+2.05R). Each step sends one notification (TP1 / TP2 / TP3 / stop / back at entry), the app shows the live state and the realised R, and `validation_report.py` counts them. The realised R assumes you followed 50% / 30% / 20% and kept the stop at the entry after TP1. The results journal (`tracker.py`, `journal.py`) is unchanged: it still records WIN at 1:2 and LOSS at -1R.

### Candle-close caching and the 0-100 score (14 Dec)
- **H1 / H4 / D1 candles are downloaded once per closed candle** (a download made at least 60 s into the candle is reused until the next candle opens; `CANDLE_CLOSE_CACHE=0` restores the plain 45 s cache). M5 / M15 / M1 and the live price keep refreshing every 45 s. Internal timestamps stay UTC (kill zones and alerts are shown in Amman time).
- **Confluence score: superseded on 15 Dec by the decision matrix below** (the 30/25/25/10/10 observing score was replaced).
- Already existing and not rebuilt: swing / sweep / displacement / FVG / OB / premium-discount detection (`structure.py`, `ict_engine.py`, `protocol_grading.py`), the lifecycle and live ladder tracking (state kept in the unified state file, not a second `trades_state.json`), the trade cards, the Office tab.

### Chart (15 Dec)
The Chart tab now draws the last 60 closed M15 candles as candlesticks (`app_snapshot.record_price` stores them), with dashed Entry / SL / TP1 / TP2 lines of the newest open signal. Open trade cards have a 'فتح الشارت' button that jumps to that market's chart.

### Trading skills in the app (15 Dec)
Office tab has a 'مهارات التداول' card with offline, rule-based versions of the skills (no AI service or key): performance review (`review.build`, Arabic, from the journal), analyst 4/4 per open trade (stored with the signal) and a health check (last scan age, Twelve Data key, last bot error). Trade cards show the analyst 4/4 line. The real Claude skills (screenshot analysis, lot size) stay in Claude chat.


### Decision matrix 0-100 and quant extras (15 Dec)
**The matrix now decides** (`SCORE_MODEL=matrix`, the default; `SCORE_MODEL=legacy` restores the vote-weighted score of the old model, which is always recorded as `legacy_score` for comparison): H4/H1 direction 25, kill zone (Amman) 15, liquidity sweep 20, structural confirmation (MSS + FVG/OB) 20, momentum / volume 10 (VWAP side 5 + RVOL >= 1.5 for 5, or ADX trend strength for those 5 when the feed has no volume), clear path 10. **>= 80 CONFIRMED, 65-79 SETUP (watch only), below 65 ignored.** All the hard gates are unchanged and still run first (mandatory checks, freshness, net R:R, structural conflicts, the two level modules). The matrix is unmeasured: compare `legacy_score` with real results before trusting it, and note that outside a kill zone a setup can still reach 85.

`indicators.py` gained pure-Python (no numpy) Kalman smoothing (`kalman`, `kalman_stretch`), session VWAP +/-1 and +/-2 sigma bands (`vwap_bands`), relative volume (`rvol`), an absorption proxy (`absorption`: volume >= 2.5x with a body under 25% of the range; a proxy, not real order flow) and `quant_view`. They are observed only: the alert shows a `Quant (observing)` line and the extra quality checks can flag `kalman_overextended`, `vwap_extreme` and `weak_adx`. Missing volume is shown as n/a, never guessed. Already existing and reused: ATR, ADX, RVOL (trend_strategies), VWAP, liquidity clustering and EQH/EQL, spread / cost filter (`cost_check`), lot size, the Asian-range sweep (`protocol_grading`).

## indicators_quant.py (15 Dec, stage 1: standalone, NOT wired into the decision yet)
Pure-Python module (no numpy/pandas/scipy, so it also runs in the APK): ATR(14) + dynamic stop (0.25 x ATR behind structure) + displacement body > 1.2 x ATR,
session VWAP with +/-1/+/-2 sigma reset at London/New York (blocks BUY above +2 sigma, SELL below -2 sigma), ADX(14) regime (< 20 = reversal only after a sweep),
same-hour RVOL over 10 days (>= 1.5; n/a without volume, never guessed), RSI(14) divergence at FVG/OB zones, TTM squeeze (BB 20/2.0 inside Keltner 20/1.5).
Check on Termux: `python -m py_compile indicators_quant.py && echo ok`. Tests: `test_indicators_quant.py`.

## Stage 2 (15 Dec): quant matrix wired in
Default `SCORE_MODEL=quant` (`protocol_grading.matrix_quant`): HTF + VWAP 25, sweep + RVOL 25, MSS/FVG-OB + displacement 25, extra (ADX>25 / RSI divergence / squeeze fired) 15, clear H1 path 10.
Vetoes cap the total at 64: BUY above +2 sigma / SELL below -2 sigma of the session VWAP; ADX < 20 unless it is a reversal after a sweep. No volume = RVOL earns nothing (never guessed).
`SCORE_MODEL=matrix` = the first matrix, `SCORE_MODEL=legacy` = the old vote score. Alerts (unified, Telegram, IFVG) show `RVOL: 1.8x | ADX: 28 | VWAP: Discount`. The stop engine is NOT changed yet (0.25 x ATR vs 0.5 x ATR is still open).

## Stop buffer 0.25 x ATR (15 Dec, owner's decision)
`stop_engine.buffer` now uses 0.25 x ATR (+ the spread weight) behind the structure for every asset class (was 0.50 forex / 0.70 gold, indices, crypto). Tighter stop = smaller risk per lot but more exits by a wick. `STOP_ATR_MULT=legacy` restores the old values, a number overrides it. Watch the first trades.

## App: open MT5 / TradingView from the Chart tab (15 Dec)
Two buttons under the chart: MT5 (or MT4, the installed app; else its store page) and Investing (16 Dec, owner's choice: opens `https://m.sa.investing.com/markets/` in the browser / Investing app; a toast names the symbol to search for. Deep links per symbol were not verified, so the page is the general markets list). Signals only, nothing is traded from the app. Manifest `<queries>` lets Android 11+ see those packages. Not tested on a phone yet.

## Why no CONFIRMED appeared (16 Dec fix)
The quant matrix was almost unreachable: feeds without volume lost the 10 RVOL points and the displacement had to be in the last 3 bars. Now: no volume = those 10 points leave the scale (total x 100/90), displacement looked for in the last 8 M15 bars, and every SETUP/IGNORE reason lists the matrix parts so the missing points are visible. The thresholds (65 / 80) and the vetoes did not change. Unmeasured on live data.

## Network retries (16 Dec)
Validation showed hundreds of `Connection reset by peer` warnings across all markets (Yahoo from the phone). `fetch_json` now retries a dropped connection twice (0.7 s, 1.4 s; `FETCH_RETRIES=0` turns it off). HTTP errors (404, 429, 5xx) are never retried here. 30-day BTC replay (8639 M5 bars): the selective engine gave 0 READY signals; the blockers are its mandatory gates (M15 structure against the side, no retested zone, HTF conflict), not the score matrix. One month, one asset: no conclusion about the strategy.

## chart_structure.py (17 Dec): chart reading, pure Python
ZigZag pivots (reversal = 1.5 x ATR), BOS / CHoCH (MSS) from the last closed candle, liquidity pools by price density (KDE peak, members within 0.15 x ATR: EQH / EQL / SR, strong = 3+ touches), `barrier_room` (room to the next pool in SL multiples, clear when >= 1.5), `amd_view` (Asian range -> sweep -> move away, aligned with the side), `kalman_view` (supports = smoothed price moves with the trade and is not over-extended, |stretch| < 2 ATR) and `absorption_view`. It reuses indicators.kalman / absorption and protocol_grading's Asian range / sweeps (nothing copied). `signal_view` now also stores `amd` and `kalman` and takes the smaller of the H1-swing room and the pool room; the matrix "extra" 15 points also accept Kalman support; the alert line shows `AMD ...` and `Kalman supports`. Already existing and unchanged: spread filter (cost <= 15% of the stop, selective / IFVG), dynamic lot (extras.lot_size) and the Arabic Action Plan. Measured on the 30-day BTC file: 0.01 s per signal view. Not a performance test.

## Trader-skill integration (17 Dec)
Inspection of `kenan-trader-analyst` (one SKILL.md) against the engine: 4/4 view (`skill_confluence`), anti-chase 1 ATR, early exit on a full M15 close, 50-75% IFVG optimal entry, TP ladder and one-risk-for-correlated-markets (`correlation_engine`, enforced by default) were ALREADY implemented. Changed: the IFVG hard-stop buffer now follows the project-wide `STOP_ATR_MULT` (default 0.25 x ATR, `legacy` = the skill's 0.5; `IFVG_SL_ATR` still overrides), so IFVG and the other engines no longer disagree. Added guard tests (`test_skill_integration.py`): Order Flow Pulse alone never confirms and cannot flip the main direction, one risk for US100/US30. Kept analysis-only: the optimal-entry band and index retracement type. No execution code anywhere.

## US100 / US30 feed delay fix (18 Dec)
`probe_index_feeds.py` on the phone showed the Yahoo futures (`NQ=F`, `YM=F`, `GC=F`) answer fine but ~10 minutes behind; the cash indices (`^NDX`, `^DJI`) are only live 13:30-20:00 UTC. The scan treated a 10-minute-old feed as "waiting for the latest M5 candle" for ever and the confirmation window (7 min) could never be met, so these markets produced nothing. Now a Yahoo futures feed is allowed a 12-minute lag (`FEED_LAG_MIN_<MARKET>` / `FEED_LAG_MIN` override, `0` = strict): the stale and "latest M5 candle" checks tolerate it and the confirmation window grows by the same lag. A delayed confirmed alert says "Feed delayed up to N min: check the LIVE price and the zone in MT5 before entering". Cash-index and Binance feeds stay strict. Gold: `GC=F` works, `XAUUSD=X` returns 404 on Yahoo (dropped), Binance `PAXGUSDT` is the live alternative (`FEED_XAUUSD=binance:PAXGUSDT`).

## Opportunity lifecycle (18 Dec): one idea = one row in the app
`opportunities.py` groups the alerts of the same idea (STATE FLIP, REVERSAL STAGE 3, ZONE APPROACH / ENTRY, RETEST, IFVG RETEST / CONFIRMED, SETUP INVALIDATED, the unified CONFIRMED) under ONE key (market + side + the invalidation anchor; anchors within 0.4% of the price are the same idea) and keeps one state: WATCH -> AWAITING_CONFIRMATION -> CONFIRMED_ENTRY, or INVALIDATED / EXPIRED (final). The watch alerts never confirm: CONFIRMED_ENTRY is reached ONLY when the unified engine issues CONFIRMED BUY / SELL (it already checks the retest, the closed confirmation candle in the direction, the intact invalidation, the room to the target and the other gates; nothing is re-decided or duplicated, and Order Flow Pulse still never enters alone). A cancelled / expired unified signal turns its row INVALIDATED / EXPIRED (`sync_unified`). Rows are stored in `app_snapshot.json` (`opps_rows`, confirmed first); the app has a new "الفرص" chip in the Trades tab showing direction, M15 / session, H1 state, invalidation level, Entry / SL / TP1-3 for confirmed entries, the alert sequence and a chart button. Watch ideas expire after 6 h without news, confirmed entries leave after 4 h, finished rows after 24 h. Alerts only: no execution anywhere. The app code is checked by the CI build (no Kotlin compiler in the sandbox).

## Counter-H1 CONFIRMED path, one lifecycle per pair (signals only)
- A BUY/SELL against the H1 trend can now be CONFIRMED, but only with: score >= 85 (90 if H4 is against it too), M15 structure and Fibonacci leg already
  in the trade direction, all six mandatory conditions, a London / New York kill zone, room to the next liquidity >= 1.5x the stop, the Asian range swept on
  the right side (AMD) and the retest in the right premium / discount half (`strategy_skills.py`). The alert carries
  "COUNTER-H1 TRADE ... use HALF the usual risk" and the app shows "عكس H1". Aligned signals now need score >= 75 (changed from 80 on 19 Dec; `UNIFIED_MIN` overrides; SETUP is 65-74). `COUNTER_TREND_CONFIRM=0` switches the path off,
  `COUNTER_TREND_CONFIRM_SCORE` changes the 85.
- `markets.canonical` strips broker suffixes (XAUUSD.m, XAUUSDm, EURUSD.pro, NAS100#): one pair, one key.
- `opportunities.py` (the correlator): after SETUP INVALIDATED the same idea (pair + side + anchor) cannot be re-armed or CONFIRMED for 6 h (the unified
  engine holds that alert back); each pair has its own TTL (`OPP_TTL_H_<PAIR>`). App label: AWAITING_CONFIRMATION = ARMED.

**Threshold change (19 Dec):** the CONFIRMED minimum is now **75** (was 80) in `unified_engine.MIN_SCORE` and the matrix grade (`protocol_grading.CONFIRM_MIN`); SETUP (watch only) is 65-74. Older README lines that say 80 describe the previous value. All hard gates are unchanged. A lower threshold means more signals, not better ones: compare results before trusting it.

## Automatic assessment on the app cards (`ai_review.py`)
Each CONFIRMED trade card shows `ai_verdict` (APPROVE / CAUTION / REJECT / N/A), `ai_score`, `ai_summary` (Arabic) and `ai_risk_note`, plus a "★ توافق عالٍ"
badge (score 80+ and real R:R >= 1:2) and a filter "عرض التوافق العالي فقط" on the open / closed lists. It is a transparent rule set over the bot's own
measurements (labelled «تقييم آلي»), NOT a language model: no API key, no network, no cost, nothing stored in the code or the APK. Missing facts show "AI: N/A"
and never break the card or the alert tone. Alerts only; it cannot open, change or block a trade. A Claude-API version is not built (needs a paid key).

### «🤖 تحليل AI (مجاني)» button (replaces the paid Claude-key option)
The paid Claude-API key field and its network call were removed (20 Dec). The button on a trade card now shows the free local assessment: the bot's own
rule-based `ai_*` fields (or, for older rows, the same rules on the card's numbers). No internet, no key, no cost; it cannot fail when the network drops.
It is not an external language model. No free external AI provider is integrated (none was verified). Alerts only.

### 20 Dec batch
- `markets.weekend_closed / market_open`: from Friday 22:00 to Sunday 22:00 UTC forex, gold and index markets are treated as closed (approximate, daylight saving
  moves the broker hour by about one); the unified engine issues no NEW CONFIRMED on them (crypto is exempt; `MARKET_HOURS_GATE=0` switches it off).
  The snapshot carries `market_state`; the Home screen shows the weekend / open state and the last successful scan time.
- Opportunity cards are matched by pair + side + time frame + anchor (0.4% relative tolerance, so forex / JPY / gold / indices / BTC all work).
- App: Home «الحكم الآن» has a refresh button (reads the latest snapshot; the bot scans on its own schedule), empty performance / week cards link to closed
  trades; Office has a UNIFIED CONFIRMED indicator + button (opens and frames the latest valid confirmed trade), the checklist header and counter are on separate
  lines, the rules text says 1% default / 2% hard cap / 0.5% against H1; opportunity cards show a counter-H1 badge and the score gap to confirmation;
  Settings has language chips and a multi-line markets field.

### Final confirmation timeframe (20 Dec)
The closed **M5** candle gives the final confirmation of an entry on every market (XAUUSD, NAS100/US100, US30, EURUSD, GBPUSD, USDJPY, ...); **BTCUSD and GBPJPY**
need a closed **M15** candle instead (`selective.confirm_tf_for`; `CONFIRM_TF_M15_MARKETS` changes the exceptions, `CONFIRM_TF_DEFAULT=m15` the default). The swing
profile keeps its M15 rule. **M1 / M3 is observation only** (reported as `m1_note`, never a condition; `M1_CONFIRM_BLOCK=1` restores the old gate). The alert shows
`Confirmation TF: M5|M15`, and so do the app cards. Bug fixed on the way: the unified engine used to treat the last M5 bar's open + 15 min as the "M15 confirmation
close", so a fresh M5 signal could wait ~10 minutes (or never be recorded); it now uses the real confirmation candle (`confirm_tf` / `confirm_bar_time`).
Forex pairs other than GBPJPY now confirm on M5 (before: always M15); the forex score keeps its M15 context points.

### Lifecycle audit fixes (20 Dec) - `test_lifecycle_scenarios.py` replays the event chains
- Confirmed entry matching: the idea's anchor (sweep / zone extreme) is matched to the setup's stop within max(0.4%, 1.5x the trade's risk), nearest first; the other
  open cards of the same idea are merged ("merged into the confirmed entry"). Before: an arbitrary open card was picked and its twin stayed ARMED.
- SETUP INVALIDATED closes every open card of the idea and cancels the confirmed signal behind it in the unified engine (Trades / Office / Home agree).
- The engine's own invalidation of a PENDING setup (M15 closed beyond the early exit) now closes the matching WATCH / ARMED cards (before: they stayed ARMED to the TTL).
- Confirmed cards follow the trade: `valid` (entry window), `trade_state`; a trade closed by target / stop leaves the confirmed entries.
- Stuck ideas say why: `blocked_by` / `blocked_kind` (TTL_EXPIRED, CONFIRMATION_CANDLE, CONFLUENCE, H1_BIAS, RR, MARKET_CLOSED, MANDATORY_MISSING, ...) on the card and
  once per change in the log (`opportunity XAUUSD buy ... stays ARMED: H1_BIAS -> ...`). `tick()` expires idle ideas each scan.

### Deterministic upgrade (20 Dec 2026)
Audit log of refusal reasons (`opportunity_audit.jsonl`), adaptive 300 s / 60 s scanning, extra skills in `strategy_skills.py`, Investing.com news layer with safe fallback, replay test `test_correlator_replay.py`. See PROJECT_STATUS.md for what is unverified.

### Vote evaluator (21 Dec 2026)
`vote_evaluator.py` merges the SMC Prime / ICT Session Scalper / Order Flow Pulse votes into one result (votes for, votes against, conflicts, independent evidence families). Same-wave evidence (FVG, CE, OB, IFVG) counts once; counter-H1 or H1/H4 opposition needs more families (`VOTE_MIN_FAMILIES_COUNTER`, default 7 of 8); aligned entries only log a shortfall unless `VOTE_FAMILIES_ENFORCE=1`. The result is written to `opportunity_audit.jsonl` (code `LOW_CONFLUENCE`) and shown on the app cards. Signals only.

### XAUUSD trial (23 Dec 2026)
`SYMBOLS=XAUUSD python ict_alerts.py` writes one lifecycle record per opportunity to `xauusd_trial.jsonl` (survives restarts; virtual trades are followed on closed M5 candles, results in R, never on MT5 prices). `python trial_report.py` prints the daily report (`--all`, `--day YYYY-MM-DD`, `--json`). Ratios appear only after 30 finished trades. Tests never touch these files.

### IFVG HOLD and the vote tally
A closed candle inside an IFVG without a prior liquidity sweep (or with H1 + M15 structure both against) is shown as `IFVG HOLD` (watch only), with the code `NO_SWEEP` / `HARD_CONFLICT` in `opportunity_audit.jsonl`. Cards show a display-only tally such as `2/3 - SMC+ICT`; SMC Prime remains the absolute veto. Alerts only, no orders.

### Selective Strategy Expansion (off by default)
`ADDONS_MODE=observe` (log only) or `enforce` (hold a CONFIRMED back) switches on the market-regime classifier and the Wyckoff / Volume Profile / VWAP / Breakout / Momentum / Ichimoku / Volatility evidence engines (see PROJECT_STATUS.md). They never create an entry, never override SMC Prime, NEWS_BLOCK, STALE_DATA or the Spread Guard, and an engine without valid data is neutral. `python addons_market_report.py` shows which engines each market can use. Alerts only.

### Smart Market Availability
Closed / holiday markets are skipped automatically (calendar per market class, daylight saving handled, holidays computed for any year) and can never reach UNIFIED CONFIRMED; BTCUSD keeps being analysed while the traditional markets are shut if its data is fresh. Broker-specific closures: `market_calendar.json`; check the rules with `python market_availability.py --verify`. `MARKET_HOURS_GATE=0` switches it off. Alerts only.

## Trial branch: monitoring, news protection and observe modes (`feature/btc-intensive-monitoring`, NOT merged, NOT pushed)
**Alerts Only.** No module here sends or places an order; there is no `order_send` / `OrderSend` in any Python file. SMC Prime stays an absolute veto and the mandatory confirmation conditions, the strategy weights (smc 35 / pulse 30 / scalper 35) and the thresholds are unchanged. Every new layer can only observe, log or *block* a signal, never create or confirm one.

**Defaults (actual state)** - every enforce mode is closed:
| Setting | Default | Meaning |
|---|---|---|
| `FEED_GUARD_MODE` | `observe` | per-source circuit breaker / backoff / price comparison are measured and logged, nothing is blocked |
| `PERF_GATE` | `observe` | the new-closed-candle gate is measured only; every scan still runs |
| `TARGET_ENGINE` | `observe` | nearest-liquidity target and Spread-to-ATR are shown / logged only |
| `MTF_CONFLICT` | `observe` | multi-timeframe conflict is shown / logged only |
| `ADAPTIVE_MODE` | `observe` | weight changes are only PROPOSED (`adaptive_proposals.py`); a version activates only after explicit approval (`ADAPTIVE_AUTO_ACTIVATE=1` is off by default) |
| `ADDONS_MODE` | `off` | optional evidence engines are off |
| `BTC_INTENSIVE` | `on` | faster scan cadence and a separate `btc_log.jsonl` for BTCUSDT only; `observe` = log only, `off` = inert. It never creates a signal |
| `CACHE_BOUNDARY_INVALIDATE` | `1` | a cached candle series is refreshed when a new candle boundary passes |
Closed set values never turn on by themselves: `enforce` must be set by you and the trial plan keeps everything on `observe`.

**News protection (live by default).** `NEWS_STRICT=auto`: forex, gold, US indices and DAX are blocked from CONFIRMED (`NEWS_DATA_UNRELIABLE`) while the calendar is missing or stale (the market is still monitored). BTC uses policy `warn` (`NEWS_POLICY_BTCUSD=warn|strict|off`): a down forex calendar never stops BTC by itself. `NEWS_STRICT=1` = legacy strict for every market, `0` = never block on calendar reliability. `INVESTING_TZ_ZONE=NY|BERLIN|UTC` makes the Investing.com clock follow daylight saving (otherwise the fixed `INVESTING_TZ_OFFSET_H` is used). If the calendar cannot be fetched on the phone the strict markets are blocked: that is intentional.

**BTCUSDT is not BTCUSD.** The bot analyses BTCUSDT from Binance (a USDT perpetual / spot price). You trade BTCUSD in MT5. The two prices differ (basis, broker spread, feed) and there is **no automatic conversion**; only a manual `offsets.json` exists. Every BTC alert carries a source line saying the levels come from Binance BTCUSDT: compare them with your MT5 chart before placing anything. PAXGUSDT is not XAUUSD either.

**New modules and logs** (all runtime files are git-ignored): `news_policy.py`, `feed_guard.py` (`feed_guard.json` state, `feed_guard_log.jsonl`), `perf_gate.py` (`perf_state.json`, `perf_metrics.jsonl`), `btc_monitor.py` (`btc_state.json`, `btc_log.jsonl`), `target_engine.py` (`target_plan_log.jsonl`), `mtf_conflict.py`, `run_context.py` (`run_context.jsonl`), `opportunity_history.py`, `performance_report.py` (`python performance_report.py`), `adaptive_proposals.py` (`python adaptive_proposals.py`), `safe_io.py`.

**Pre-trial hardening (this change)**
- `target_engine.py`: a liquidity target whose R after the buffer is below `MIN_NET_RR` (default 2.0) is rejected (`TP_DYNAMIC_REJECTED`, field `tp_dynamic_rejected`); the original TP is kept and the alert says so. `TP_BELOW_FLOOR` is an informational note when the original TP is itself under the floor; it is never altered here.
- `feed_guard.py`: `candle_quality` lines are de-duplicated per market / timeframe / problem for `FEED_QUALITY_DEDUPE_S` (default 1800 s) with a `suppressed_since_last` counter. The events log rotates at `FEED_LOG_MAX_BYTES` (default 5,000,000) by RENAMING to `<log>.<unix time>`: nothing is deleted and the circuit-breaker state file is untouched.
- Report/log readers (`safe_io.py`, `performance_report`, `run_context`, `opportunity_history`, `adaptive_learning_engine`, `adaptive_proposals`) skip damaged or incomplete rows. A damaged log can only make a report show "DATA PROBLEMS"; it cannot stop the bot or change a decision.

**Not proven.** No real-data backtest was possible in the build environment; none of these layers is shown to improve results. R in the reports is approximate (win = R:R to TP2, loss = -1R, before costs).

## Phase 1 clean-up (branch `feature/confirm-cleanup`): thresholds and duplicated indicators - no behaviour change
**Current thresholds (this supersedes older lines above that say 80 or 85):** the unified CONFIRMED minimum is **75** (`unified_engine.MIN_SCORE`, same value as `protocol_grading.CONFIRM_MIN`; `UNIFIED_MIN` overrides). SETUP (watch only) is 70 to below 75. A BUY/SELL against the H1 trend needs 85 (90 if H4 is against it too). The R:R floor is `MIN_NET_RR` (2.0). Separate gates that really are 80: the analysis engine `ANALYSIS_MIN`. `shadow_score.MIN_SCORE` (85) only measures, it never decides. Earlier README lines with 80 / 85 are history.

**Duplicated indicators (measured, not merged, because merging would change decisions):**
- RSI: three implementations (`indicators.rsi`, `indicators_quant.rsi`, `trend_strategies.rsi_series`) give the same value; ATR: `indicators.atr_simple`, `volatility_engine.atr_series` and `trend_strategies.atr` are identical, while Wilder `indicators_quant.atr14`, `structure.atr_at` and `displacement_engine.atr_at` are three DIFFERENT smoothings.
- VWAP: one function computes the value (`indicators.vwap_bands`), but there are **two different session anchors**: `indicators.session_start` (per-market anchor; used by the main chain's VWAP line and the add-on VWAP view) and `indicators_quant.session_start` (latest of London 08:00 / New York open; used by the quant score matrix and its +-2 sigma veto). They are the same only for BTCUSD. Making them one is a behaviour change and needs your decision.
- `test_indicator_consistency.py` pins all of this so any future change is deliberate.


**Measuring the VWAP anchor difference (`vwap_anchor_compare.py`, measurement only):** `python vwap_anchor_compare.py XAUUSD XAUUSD_M15.csv` (CSV from `export_candles.py` / `fetch_*_history.py` / an MT5 export) reports, on closed candles with no look-ahead, how often the two anchors put the price on different sides of VWAP and how often the +-2 sigma veto disagrees. It writes nothing and changes no decision. Run it on your phone with real candles before deciding whether to unify the anchors.

## Confirmation diagnostics (branch `feature/confirmation-diagnostics`): why an ARMED idea has not become CONFIRMED - read only
`confirmation_diagnostics.py` shows, per mandatory condition of the main SELECTIVE chain, **PASS / FAIL / PENDING / DATA UNAVAILABLE** with a reason: market and data, H1/H4, sweep, CHoCH/MSS, displacement, FVG/OB, retest, closed M15 confirmation. PENDING = the structure stands and the retest / next closed confirmation candle is still to come. DATA UNAVAILABLE = it could not be evaluated (stale data, too few candles, the scan stopped earlier, or a fact the chain does not report while waiting, such as displacement). Cards in WATCH / ARMED carry it (`diag`), the app lists it under the reason, and `python unified_board.py` prints it for every market that has a main-chain status.
- "independent evidence 0/0" used to be a default shown when there was no main-chain signal; it now says "not evaluated (no main-chain signal)". Real counts appear once a main signal exists.
- The main-chain WAIT status was lost for a single-profile scan and overwritten by the last profile when several run; now every scan keeps its status and the profile closest to passing stays the headline (within `DIAG_KEEP_S`=120 s).
- Nothing here decides anything: no condition, threshold, weight or veto changed (tests assert `decide()` is identical with and without it). The Kotlin part is compiled only by GitHub Actions: not verified locally.
