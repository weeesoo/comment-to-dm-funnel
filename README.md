# comment-to-dm-funnel

Watches Instagram and Facebook comments for a keyword, sends the commenter a private DM with the right link, and tracks the whole path from comment to click to sale.

## The problem

A Gulf or Egyptian brand posts a product, and the comments fill with `بكام` and `السعر`, so someone on the marketing team copies each username, opens a DM, pastes the price and sends the link. On a post with 300 comments that is five hours of copying and pasting, and the leads that arrive at night get answered by a competitor first. Without a tracked link, the agency cannot show the client which comment produced which sale.

## What it does

- Receives Instagram and Facebook comment webhooks, verifies Meta's signature, and answers Meta in milliseconds so the event is never retried into a duplicate.
- Matches Arabic keywords regardless of how they were typed: `سعر`, `السعر`, `سعرها`, `بسعر`, `بكام`, `كم`, plus English `price` / `how much`. Emoji-only comments never match by accident.
- Sends a private reply (the official Meta private-reply API, not a cold DM) from a per-campaign template in Egyptian or Gulf Arabic, filled with the commenter's name and a unique short link.
- Enforces the rules that keep an account safe: one DM per person per campaign inside the cooldown window, a hard hourly cap, and quiet hours that hold a DM until the morning instead of firing at 2am.
- Tracks every DM with its own short link: `GET /r/<token>` records the click and redirects to the campaign URL with UTM tags and the token.
- Attributes sales: `python -m src.cli convert --token ... --value 1450` marks a conversion, and the report gives comments, DMs, clicks, sales, click rate, conversion rate and revenue per campaign.

## How it works

```
comment webhook (Instagram / Facebook)
        |
   webhook.py     signature check, payload flattening, fast 200 to Meta
        |
   campaigns.py   keyword match -> campaign (platform, template, link, limits)
        |
   funnel.py      dedupe -> cooldown -> quiet hours -> hourly cap -> send
        |
   transport.py   console (mock) | Meta Graph private reply
        |
   store.py       SQLite: comments, dms, links, clicks, conversions
        |
   /r/<token>     click recorded, 302 to the tagged campaign URL
```

Everything is standard library: `http.server` for the webhook and the redirect, `urllib` for the Graph API, `sqlite3` for state. No framework, no worker queue, no vendor lock-in.

## Quickstart

```bash
cp .env.example .env
python3 -m unittest discover -s tests -t .      # 41 tests, no network
python3 -m src.demo                             # 8 comments -> DMs -> report
```

Python 3.10+. No third-party packages.

Replay a comment file against your own campaigns and read the report:

```bash
python3 -m src.cli replay samples/comments.json
python3 -m src.cli report
```

## Runs without keys

`MOCK_MODE=true` is the default: DMs print to the console with the exact text and short link a customer would receive, while the full rule engine, the SQLite store, the short links, the click tracking and the report all run for real. `samples/comments.json` contains eight comments that exercise every path: two sends, a cooldown block, a quiet-hours hold, an ignored emoji comment, a duplicate webhook, and a Gulf Facebook lead. A client can see the whole funnel, including the report with revenue, in one command, before any Meta app exists.

Going live needs a Meta app with `instagram_manage_messages` (or `pages_messaging`) and the webhook subscribed to `comments` / `feed`. Then set `MOCK_MODE=false` and the tokens, and nothing else changes.

## Business value

Who pays: social media agencies and in-house marketing teams running paid and organic campaigns for Gulf and Egyptian brands, especially e-commerce, real estate, clinics and restaurants, where the comment section is the first sales conversation.

What it saves: the manual DM queue, which is five hours on a 300-comment post, and the leads that die unanswered overnight. It also gives the agency the number it currently cannot show: which campaign produced which sale. A campaign that sends 200 DMs, gets a 25% click rate and a 3% purchase rate at an average order of 1,500 EGP returns about 9,000 EGP in attributed revenue, per post, with no model cost and one Meta conversation per customer.

## بالعربي

**تحويل تعليقات إنستجرام وفيسبوك لرسائل خاصة بلينك متتبَّع، ومنها للمبيعات.**

المشكلة: البوست بيتملي تعليقات `بكام` و`السعر`، وحد من الفريق بيقعد ينسخ اسم كل واحد ويفتح رسالة ويبعت السعر واللينك. بوست فيه 300 تعليق = خمس ساعات شغل يدوي، ومحدش عارف بعدها أي تعليق جاب مبيعة.

الأداة بتعمل إيه: بتراقب التعليقات، وتفهم الكلمة المفتاحية بأي طريقة اتكتبت بيها (`سعر`، `السعر`، `سعرها`، `بكام`، `price`)، وتبعت رد خاص رسمي من Meta فيه اسم العميل ولينك قصير خاص بيه. وبتحمي الحساب: رسالة واحدة لكل شخص في كل حملة خلال مدة الانتظار، وحد أقصى في الساعة، ووقت هادي بالليل.

وبتتبع كل خطوة: الضغط على اللينك بيتسجل، والبيع بيتحسب على اللينك، والتقرير بيوريك التعليقات والرسائل والضغطات والمبيعات ونسبة التحويل والإيراد لكل حملة.

طريقة التشغيل:

```bash
cp .env.example .env
python3 -m unittest discover -s tests -t .
python3 -m src.demo
```

من غير أي API key: كل حاجة بتشتغل، والرسائل بتظهر على الكونسول بنفس نصها ولينكها، والثمانية تعليقات اللي في `samples/` بتوضح كل الحالات: إرسال، ومنع بسبب مدة الانتظار، وتأجيل بسبب الوقت الهادئ، وتعليق إيموجي بس، وتعليق مكرر من Meta، وعميل خليجي من فيسبوك.

المكسب: توفير خمس ساعات على كل بوست كبير، وعدم ضياع العملاء اللي بيسألوا بالليل، وأرقام واضحة للعميل: كل حملة جابت كام مبيعة.

## License

MIT - see [LICENSE](LICENSE).
