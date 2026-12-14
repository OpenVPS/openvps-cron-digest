# openvps-cron-digest

أداة تقرا لوج الـ cron وتقول لك إيه اللي اشتغل فعلاً: كل أمر وعدد مرات تشغيله وآخر مرة، ولو عايز، تقارنه بقائمة jobs متوقعة وتنبّهك على اللي وقف. مش محتاجة تضيف أي حاجة للـ jobs نفسها. بايثون 3 بدون مكتبات.

Reads the cron log and tells you what actually ran: every command, how many times, and when it last ran. Give it a list of expected jobs and it flags the ones that stopped. Nothing has to be added to the jobs themselves. Pure Python 3, no dependencies.

## التثبيت / Install

```bash
git clone https://github.com/OpenVPS/openvps-cron-digest.git
cd openvps-cron-digest
```

## الاستخدام / Usage

```bash
# إيه اللي اشتغل في آخر 24 ساعة
python3 cron_digest.py --log /var/log/syslog

# آخر 6 ساعات، أعلى 5 أوامر بس
python3 cron_digest.py --log /var/log/syslog --hours 6 --top 5

# قارن بقائمة jobs متوقعة
python3 cron_digest.py --log /var/log/syslog --expect jobs.json
```

- `--log`: ملف اللوج (الافتراضي /var/log/syslog) / log file.
- `--hours`: يرجع كام ساعة لورا (الافتراضي 24) / lookback window.
- `--expect`: ملف JSON بالـ jobs اللي المفروض تشتغل / expected jobs file.
- `--top`: يعرض أول N أمر بس / show only the N most recent commands.
- `--json`: مخرجات JSON / JSON output.

ملف الـ jobs:

```json
{
  "jobs": [
    {"name": "nightly-backup", "match": "backup.sh", "max_gap_hours": 26},
    {"name": "laravel-scheduler", "match": "schedule:run", "max_gap_hours": 2}
  ]
}
```

- `match`: جزء من نص الأمر اللي بيدور عليه / substring to match in the command.
- `max_gap_hours`: أقصى مدة مسموحة بين آخر تشغيل والآن / how old the last run may be.

المخرجات / Output:

```
cron-digest: /var/log/syslog, last 24 hours, 8 run(s)
    1x  root       last 2026-12-14 12:25:26  /usr/bin/run-parts /etc/cron.hourly
    3x  root       last 2026-12-14 11:25:26  /opt/backup.sh --full
    1x  www-data   last 2026-12-14 11:45:26  php /var/www/app/artisan schedule:run
expected jobs
  OK    nightly-backup     3x, last 2026-12-14 11:25:26
  FAIL  missing-job        no run found in the log window
RESULT  PROBLEM
```

بيقرا شكلين من اللوج: صيغة syslog العادية (`Dec 14 03:00:01 host CRON[123]: (root) CMD (...)`) وصيغة journald/ISO اللي فيها السنة والمنطقة الزمنية.

It understands both the classic syslog line and the ISO/journald style with a year and timezone, and it reads syslog times as local time (they carry no year).

أكواد الخروج / Exit codes:

- `0`: كل الـ jobs المتوقعة اشتغلت في وقتها، أو مفيش قائمة متوقعة / everything expected ran in time.
- `1`: فيه job ناقص أو متأخر / something is missing or late.
- `2`: اللوج أو ملف الإعداد مش مقروء / the log or config could not be read.

## كل يوم بـ cron / Daily cron

```bash
0 9 * * * python3 /opt/openvps-cron-digest/cron_digest.py --log /var/log/syslog --expect /opt/openvps-cron-digest/jobs.json || echo "cron job missed" | mail -s "cron digest" you@example.com
```

## ملحوظة / Note

على أنظمة systemd الـ cron بيكتب في الـ journal مش في syslog، فاستخدم `journalctl -u cron --output=short-iso > /var/log/cron.log` أو خلي rsyslog يكتبه في ملف، وبعدين وجّه الأداة على الملف ده.

On systemd machines cron writes to the journal rather than syslog, so export it first (`journalctl -u cron --output=short-iso > /var/log/cron.log`) or configure rsyslog to keep a file, then point the tool at that file.

## الترخيص / License

MIT
