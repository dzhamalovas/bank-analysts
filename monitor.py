# -*- coding: utf-8 -*-
"""Ежедневный сбор вакансий аналитиков в банках и финтехе через API hh.ru.

  py monitor.py                  собрать новые вакансии и открыть сайт
  py monitor.py --install 10:00  запускать каждый день в 10:00 (Windows)
  py monitor.py --uninstall      отключить ежедневный запуск
  py monitor.py --rebuild        пересобрать сайт без обращения к hh.ru
  python monitor.py --cloud      режим GitHub Actions: ключи берутся из секретов репозитория

Ключи лежат в файле .env рядом с программой. Никому его не отправляйте.
Нужен только Python 3.8+, дополнительные библиотеки не нужны.
"""
import datetime as dt, html, json, os, re, subprocess, sys, time, traceback, webbrowser
import urllib.error, urllib.parse, urllib.request
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
p_ = lambda *a: os.path.join(HERE, *a)
ENV, BASE, SITE, LOG, INDEX = p_(".env"), p_("data", "vacancies.json"), p_("data", "site.js"), p_("data", "log.txt"), p_("index.html")
API, PAUSE, PER_PAGE, DEPTH, JOB = "https://api.hh.ru", 0.35, 100, 2000, "HH Monitor"
CORE = {"150": "Бизнес-аналитик", "148": "Системный аналитик", "156": "Аналитик данных / BI", "164": "Продуктовый аналитик"}
NEAR = ["10", "165", "157", "134", "163"]
EXPERIENCE = ["noExperience", "between1And3", "between3And6", "moreThan6"]
CLOUD = False      # запуск на GitHub Actions
IS_ANALYST = re.compile(r"аналити|analy", re.I)
BAD_EMPLOYER = re.compile(r'Гринатом|РОСНАНО|Деловые Решения|Sminex|Аэропорты|ЕВРАЗ|Экспомобилити|^Лучи|Sputnik|ОВК М|ВАНДЛ|Конкурентные Закупки|РУСАУДИТ|МТС Финансы|^Kept|Смарт Горизонт|^\?$|Группа страховых компаний|^$|РусГидро|ФСК|ИНФОРМАУДИТСЕРВИС|SCHNEIDER|Открытая мобильная|АйТи-Сервис|Ренессанс-Луганск|Первые ИТ|Коллегия Юристов|РН-Учет|Вкусно|Veta|Аудиторско-консалтинговое|Ренессанс Девелопмент|Антарес|Финвектор|Расчетный центр Урала|Ломбард')
BAD_TITLE = re.compile(r'Преподаватель|маркетолог|Бухгалтер-аналитик|Главный бухгалтер|HR-аналитик|Провизор|аналитик-редактор|Инженер прикладной|SOC|SOAR|Vulnerability|VM$|информационной безопасности|Количественный|целевых маркетинговых|событийного маркетинга',re.I)

# Словарь: навык, тип, что сначала вычеркнуть, что искать
SKILLS = [
    ('SQL', 'hard',
     '',
     'sql|postgre|clickhouse|greenplum|oracle'),
    ('Python', 'hard',
     '',
     'python|pandas|pyspark|jupyter'),
    ('Excel/VBA', 'hard',
     '',
     'excel|эксель|\\bvba\\b|google sheets|гугл[- ]таблиц'),
    ('BI-инструменты (Power BI, Tableau, DataLens…)', 'hard',
     '',
     'power ?bi|tableau|datalens|qlik|superset|metabase|looker|fine ?bi|\\bbi\\b|grafana'),
    ('BPMN/моделирование процессов', 'hard',
     '',
     'bpmn|\\baris\\b|camunda|процессн[а-яё]+ моделир|моделирован[а-яё]+ (бизнес-)?процесс|\\bbpm\\b|\\bepc\\b|idef'),
    ('UML/диаграммы', 'hard',
     '',
     '\\buml\\b|plantuml|sequence|диаграмм|draw\\.?io|archimate|архимейт|(?<![a-z0-9])c4(?![a-z0-9])'),
    ('Jira/Confluence', 'hard',
     '',
     'jira|confluence|youtrack|redmine'),
    ('REST/API/интеграции', 'hard',
     '',
     '\\brest\\b|\\bapi\\b|swagger|openapi|\\bsoap\\b|интеграци|postman|микросервис|grpc|graphql'),
    ('Kafka/JSON/XML/очереди', 'hard',
     '',
     'kafka|rabbit|\\bjson\\b|\\bxml\\b|\\bmq\\b|очеред|\\bxsd\\b|protobuf|avro'),
    ('DWH/ETL/Big Data', 'hard',
     '',
     '\\bdwh\\b|\\betl\\b|\\belt\\b|хранилищ[а-яё]+ данных|airflow|spark|hadoop|big ?data|data lake|озер[а-яё]+ данных|arenadata|(?<![а-яё])хд(?![а-яё])'),
    ('1С/SAP/ERP', 'hard',
     '',
     '(?<![а-яa-z0-9])1[сc](?![а-яa-z])|\\bsap\\b|\\berp\\b|(?<![а-яё])ерп(?![а-яё])'),
    ('АБС/банковские системы', 'hard',
     '',
     '(?<![а-яё])абс(?![а-яё])|цфт|diasoft|ibso|ибсо|core banking|colvir|процессинг'),
    ('Agile/Scrum/Kanban', 'hard',
     '',
     'agile|scrum|kanban|скрам|канбан|гибк[а-яё]+ методолог'),
    ('A/B-тесты и статистика', 'hard',
     '',
     'a/b|ab-тест|а/б|статистическ|статистик|гипотез|регресс|эконометрик|p-value'),
    ('ML/скоринг', 'hard',
     '',
     '\\bml\\b|машинн[а-яё]+ обучен|скоринг|data scientist|catboost|xgboost|lightgbm|sklearn|scikit'),
    ('Регуляторика/отчётность/комплаенс', 'hard',
     '',
     'регулятор|цб рф|банк[а-яё]* россии|комплаенс|compliance|мсфо|рсбу|\\bifrs\\b|(?<![а-яё])под/фт|отчетност|отчётност|базел|basel|115-фз|санкц|\\bkyc\\b'),
    ('Финансовый анализ/юнит-экономика', 'hard',
     '',
     'финансов[а-яё]+ (анализ|модел)|юнит-?экономик|unit economics|p&l|\\bpnl\\b|бюджетирован|экономическ[а-яё]+ (анализ|модел)|\\bnpv\\b|ebitda'),
    ('Английский язык', 'hard',
     '',
     'английск|english|\\bb[12]\\b|intermediate'),
    ('Коммуникация', 'soft',
     '',
     'коммуникативн|коммуникац|навык[а-яё]+ общения|письменн[а-яё]+ и устн'),
    ('Аналитическое/системное мышление', 'soft',
     '',
     'аналитическ[а-яё]+ (мышлен|склад|способност|навык)|системн[а-яё]+ мышлен|логическ[а-яё]+ мышлен|структурн[а-яё]+ мышлен|критическ[а-яё]+ мышлен'),
    ('Командная работа', 'soft',
     '',
     'командн[а-яё]+ (работ|игрок)|работ[а-яё]+ в команде|team ?player'),
    ('Ответственность/самостоятельность', 'soft',
     '',
     'ответственн|самостоятельн'),
    ('Инициативность/проактивность', 'soft',
     '',
     'инициатив|проактив|proactive'),
    ('Внимательность к деталям', 'soft',
     '',
     'внимательн|аккуратн|педантичн|внимани[а-яё]+ к деталям'),
    ('Обучаемость', 'soft',
     '',
     'обучаем|готовност[а-яё]+ (к )?(обучен|учиться)|желани[а-яё]+ (учиться|развиваться)'),
    ('Стрессоустойчивость/многозадачность', 'soft',
     '',
     'стрессоустойчив|многозадачн'),
    ('Презентации/выступления', 'soft',
     '',
     'презентац|выступлен|powerpoint'),
    ('Лидерство/наставничество', 'soft',
     '',
     'наставни|менторств|лидерск|лидерств|управлен[а-яё]+ команд|руководств[а-яё]+ команд|развити[а-яё]+ команд|менторинг'),
    ('Организованность/тайм-менеджмент', 'soft',
     '',
     'организованн|тайм-?менеджмент|управлен[а-яё]+ времен|приоритизац|расставлять приоритет'),
    ('Спецификации/ТЗ/user stories', 'hard',
     '',
     'техническ[а-яё]+ задани|(?<![а-яё])тз(?![а-яё])|\\bbrd\\b|\\bfrd\\b|user stor|use case|пользовательск[а-яё]+ истори|спецификац|функциональн[а-яё]+ требовани|бизнес-требован'),
    ('LLM/ИИ', 'hard',
     '',
     '\\bllm\\b|\\bgpt\\b|нейросет|искусственн[а-яё]+ интеллект|(?<![а-яё])ии(?![а-яё])|(?<![а-яё])ии-|\\bai\\b|\\bai-|генеративн|промпт|\\brag\\b|\\bmcp\\b|gigachat|гигачат|copilot'),
    ('Стейкхолдеры/переговоры', 'soft',
     '',
     'стейкхолдер|stakeholder|заинтересованн[а-яё]+ сторон|переговор'),
    ('Data governance/качество данных', 'hard',
     '',
     'data governance|качеств[а-яё]+ данных|data quality|управлен[а-яё]+ данными|метаданн'),
    ('Тестирование/UAT', 'hard',
     '(стресс|a\\/b|а\\/б|\\bab|аб)[- ]?тест[а-яё]*|тестирован[а-яё]+ (гипотез|математ|модел)|автотест[а-яё]*',
     'тестирован|\\buat\\b|тест-кейс|тест-план|приемочн|приёмочн|\\bqa\\b'),
    ('Дашборды/визуализация', 'hard',
     '',
     'дашборд|dashboard|визуализац|tableau|power ?bi|datalens|superset|metabase|qlik|grafana|looker|fine ?bi'),
    ('Продуктовые метрики (CR, LTV, retention…)', 'hard',
     '(преми|бонус|квартальн|оклад|вознагражд)[^.;•]{0,70}kpi|kpi[^.;•]{0,30}(преми|бонус)|(риск|ml|hr)[- ]?метрик[а-яё]*',
     'продуктов[а-яё]+ метрик|бизнес-метрик|метрик[а-яё]* продукт|ключев[а-яё]+ (продуктов[а-яё]+ )?метрик|\\bkpi\\b|retention|\\bltv\\b|\\bcac\\b|\\barpu\\b|воронк|юнит-?экономик|unit economics|\\bmau\\b|\\bdau\\b|\\bnps\\b|конверси'),
    ('Архитектура/проектирование', 'hard',
     '',
     'архитектур|микросервис|(?<![a-z0-9])c4(?![a-z0-9])|проектирован[а-яё]+ (систем|интеграц|архитектур|решен|api|интерфейс|баз)|высокоуровнев'),
    ('Git/CI-CD/DevOps', 'hard',
     '',
     '\\bgit\\b|gitlab|github|ci/cd|docker|kubernetes|jenkins|devops|bitbucket'),
]


ENV_TEMPLATE = """# Ключи приложения с dev.hh.ru. Никому не отправляйте этот файл.
# Почта, указанная в заявке на dev.hh.ru
HH_EMAIL=
HH_CLIENT_ID=
HH_CLIENT_SECRET=
# 1 - хранить полные тексты открытых вакансий, 0 - только навыки и ссылки
KEEP_TEXT=0
"""


class Stop(Exception):
    """Понятная человеку причина остановки."""


# ---------- настройки и доступ ----------
def cards():
    """Показывать ли отдельные вакансии. В облаке по умолчанию только обобщённая статистика."""
    return not CLOUD or os.environ.get("SHOW_CARDS") == "1"


def read_env():
    if CLOUD:
        env = {k: os.environ.get(k, "").strip() for k in ("HH_EMAIL", "HH_CLIENT_ID", "HH_CLIENT_SECRET", "HH_TOKEN")}
        if not (env["HH_EMAIL"] and env["HH_CLIENT_ID"] and env["HH_CLIENT_SECRET"]):
            raise Stop("Добавьте секреты HH_EMAIL, HH_CLIENT_ID и HH_CLIENT_SECRET: Settings, Secrets and variables, Actions.")
        return env
    if not os.path.exists(ENV):
        with open(ENV, "w", encoding="utf-8") as f:
            f.write(ENV_TEMPLATE)
        if os.name == "nt" and "--auto" not in sys.argv:
            subprocess.Popen(["notepad", ENV])
        raise Stop("Создан файл .env. Впишите в него ключи, сохраните и запустите программу ещё раз.")
    env = {}
    with open(ENV, encoding="utf-8-sig") as f:
        for line in f:
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1); env[k.strip()] = v.strip().strip("\"'")
    if not env.get("HH_EMAIL"):
        raise Stop("В .env не заполнена строка HH_EMAIL.")
    if not env.get("HH_TOKEN") and not (env.get("HH_CLIENT_ID") and env.get("HH_CLIENT_SECRET")):
        raise Stop("В .env нет ключей: заполните HH_CLIENT_ID и HH_CLIENT_SECRET.")
    return env


def save_token(token):
    """Токен хранится в .env: повторный запрос отменил бы прежний."""
    if CLOUD:
        return
    with open(ENV, encoding="utf-8-sig") as f:
        lines = [x for x in f.read().splitlines() if not x.startswith("HH_TOKEN=")]
    with open(ENV, "w", encoding="utf-8") as f:
        f.write("\n".join(lines + ["HH_TOKEN=" + token]) + "\n")


class HH:
    def __init__(self, env):
        self.env, self.token, self.renewed, self.calls = env, env.get("HH_TOKEN"), False, 0
        self.agent = "SeminarVacancyResearch/1.0 (%s)" % env["HH_EMAIL"]

    def new_token(self):
        if not (self.env.get("HH_CLIENT_ID") and self.env.get("HH_CLIENT_SECRET")):
            raise Stop("hh.ru не принял токен. Впишите в .env HH_CLIENT_ID и HH_CLIENT_SECRET.")
        data = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self.env["HH_CLIENT_ID"],
                                       "client_secret": self.env["HH_CLIENT_SECRET"]}).encode()
        req = urllib.request.Request(API + "/token", data=data, headers={"User-Agent": self.agent, "HH-User-Agent": self.agent})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                self.token = json.loads(r.read().decode())["access_token"]
        except urllib.error.HTTPError as e:
            raise Stop("hh.ru не выдал токен (код %s). Проверьте HH_CLIENT_ID и HH_CLIENT_SECRET." % e.code)
        except (urllib.error.URLError, OSError):
            raise Stop("Нет связи с hh.ru. Проверьте интернет.")
        save_token(self.token); self.renewed = True

    def get(self, path, params=None):
        if not self.token:
            self.new_token()
        url = API + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
        for n in range(4):
            time.sleep(PAUSE); self.calls += 1
            head = {"Authorization": "Bearer " + self.token, "User-Agent": self.agent, "HH-User-Agent": self.agent}
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=30) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")
                if e.code == 404:
                    return None
                if e.code in (401, 403) and re.search(r"token|oauth|bad_auth", body) and not self.renewed:
                    self.new_token(); continue
                if e.code >= 500 and n < 3:
                    time.sleep(3 * (n + 1)); continue
                if "captcha" in body:
                    raise Stop("hh.ru попросил капчу. Программа её не обходит. Попробуйте завтра.")
                if e.code == 429:
                    raise Stop("hh.ru просит делать запросы реже. Попробуйте позже.")
                raise Stop("hh.ru ответил ошибкой %s." % e.code)
            except (urllib.error.URLError, OSError):
                if n == 3:
                    raise Stop("Нет связи с hh.ru. Проверьте интернет.")
                time.sleep(3 * (n + 1))
        raise Stop("hh.ru не отвечает.")

    def search(self, params):
        p = dict(params, per_page=PER_PAGE, area="113"); first = self.get("/vacancies", dict(p, page=0))
        items = list(first["items"])
        for page in range(1, min(first["pages"], DEPTH // PER_PAGE)):
            items += self.get("/vacancies", dict(p, page=page))["items"]
        return items


# ---------- разбор вакансии ----------
def text(s):
    s = re.sub(r"<li[^>]*>", "\n- ", s or ""); s = re.sub(r"<br\s*/?>|</p>|</ul>|</ol>|</div>|</h\d>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", "", s)); return re.sub(r"\n\s*\n\s*(\n\s*)+", "\n\n", s).strip()


PLUS=re.compile(r'(?<![а-яёa-z»"])плюс(ом|ы?)\b(?! работы| есть| к )|преимуществ(ом|о)\b|желательн|приветству|nice to have|как преимущество|пожелания$',re.I)
OFFER=re.compile(r'предлага|предложи|услови|гаранти|льгот|бенефит|плюшк|обеспечи|забота|почему|бонус|взамен|what we offer|корпоративн|с нами|работа у нас|у нас (классно|ты|вы)|обещает|оформлени|получают|присоединя|офис|обучение|всё? будет топ|плюсы работы|что ты получ|что вы получ|мотивац|компенсац',re.I)
REQ=re.compile(r'требовани|ожида|жд[её]м|кого (мы )?ищем|мы ищем|идеальн\w+ кандидат|пожелания к кандидат|важно|важны|подойд[её]т|подход(ишь|ите)|потребу|необходимо$|нужно от|нужно для|нужны$|навык|компетенц|квалификац|стек|технологии$|опыт работы|образование|обязательно|качества|hard|soft|requirements|для этого нужно|ценим|у тебя получится|нам нуж|что нужно$|от (вас|тебя)|знани|мы рады|будет здорово',re.I)
TASK=re.compile(r'обязанност|задач|предстоит|чем (ты |вы |нужно |тебе |вам |будет |будете |будешь )*заним|что (нужно |надо |ты |вы |будете |будешь )*(делать|будете|будешь)|вы будете|ты будешь|функци|зона ответственн|responsibilit|сбор и анализ треб|что делать|роль предполагает|твоя роль|примеры',re.I)
ABOUT=re.compile(r'о нас|о компании|о команде|о проекте|о продукте|о роли|кто мы|цифр|проект$|продукт|как мы работаем|миссия|описание|о вакансии|отбор|отклик|процесс$|этап|команда|об? \w+$|привет',re.I)
def head(l):
    t=re.sub(r'[^\w\s/-]','',l).strip()
    if not t or len(t)>75 or len(t.split())>9: return None
    if re.match(r'(о|об|кто мы|как мы работаем|миссия) ?\b(?! том)',t,re.I) and len(t.split())<=6: return 'about'
    if PLUS.search(t): return 'plus'
    if re.search(r'задач|обязанност',t,re.I) and not re.search('требован',t,re.I): return 'task'
    if OFFER.search(t) and not re.search('требован|ожида',t,re.I): return 'offer'
    if TASK.search(t): return 'task'
    if REQ.search(t): return 'req'
    if ABOUT.search(t): return 'about'
    return None
def lines(text):
    """[(блок, строка)]; строка внутри требований с «будет плюсом» относится к желательным"""
    cur='about';out=[]
    for raw in text.split('\n'):
        l=raw.strip()
        if not l: continue
        item=l.startswith(('-','•','·','—','–','*','●','✓','✔'))
        if not item:
            m=re.match(r'^([^:]{3,75}):\s*(.*)$',l)
            c=head(m[1] if m else l) if (m or len(l)<75) else None
            if c=='about' and cur in('task','req','plus') and not re.match(r'(о |об |кто мы|как мы|наш[аи]? |отбор|этап|процесс|как )',l,re.I): c=None
            if c and (m or len(l.split())<=8):
                cur=c
                if m and m[2]: out.append((cur,m[2]))
                continue
            if m and not m[2] and cur not in('req','plus','task'): cur='other' if not c else c
        out.append(('plus' if cur in('req','task') and PLUS.search(l) and not re.search('декретн',l,re.I) else cur,l))
    return out

def level(title, exp):
    t = title.lower()
    if re.search(r"junior|младш|стаж[её]р|начинающ|intern|trainee", t): return "Junior"
    if re.search(r"middle|миддл|мидл", t): return "Middle"
    if re.search(r"senior|старш|ведущ|главн|lead|руководител|principal|лид ", t): return "Senior"
    return {"Нет опыта": "Junior", "От 1 года до 3 лет": "Junior", "От 3 до 6 лет": "Middle", "Более 6 лет": "Senior"}.get(exp, "")


def role(title, roles):
    t = title.lower()
    for pat, name in ((r"системн\w+[ -]+аналит|system analyst|systems analyst", "Системный аналитик"),
                      (r"бизнес-?\s?аналит|business analyst", "Бизнес-аналитик"),
                      (r"продуктов\w+ аналит|product analyst|аналитик\w* продукт", "Продуктовый аналитик"),
                      (r"аналитик\w* (данных|dwh|bi\b)|data[ -]analy|bi[ -]аналит|data аналит", "Аналитик данных / BI")):
        if re.search(pat, t): return name
    return next((CORE[r] for r in roles if r in CORE), "Смежные роли")


def tag(s):
    s = s.lower()
    return {i for i, (_, _, pre, pat) in enumerate(SKILLS) if re.search(pat, re.sub(pre, " ", s, flags=re.A) if pre else s, re.A)}


def pay(s):
    """Зарплата в рублях на руки: [от, до] или None."""
    if not s or s.get("currency") not in ("RUR", "RUB") or (s.get("mode") or {}).get("id", "MONTH") != "MONTH":
        return None
    k = 0.87 if s.get("gross") else 1
    r = [round(x * k / 1000) if x else None for x in (s.get("from"), s.get("to"))]
    return r if any(r) else None


NAMED = re.compile(r"junior|младш|стаж[её]р|начинающ|intern|trainee|middle|миддл|мидл|senior|старш|ведущ|главн|lead|руководител|principal|лид ", re.I)
CARD = {"Нет опыта": 0, "От 1 года до 3 лет": 1, "От 3 до 6 лет": 3, "Более 6 лет": 6}
YEARS = re.compile(r"(?:опыт|стаж)[^.;:!?\n]{0,110}?(?:от|не менее|более|минимум)\s*(\d{1,2})[\s-]*(?:х|ти|рех|рёх)?\s*(?:лет|года?)\b"
                   r"|(?:от|не менее|более|минимум)\s*(\d{1,2})[\s-]*(?:х|ти)?\s*(?:лет|года?)\s*(?:опыта|стажа)", re.I)
FORMAT = {"REMOTE": "удалённо", "HYBRID": "гибрид", "ON_SITE": "офис", "FIELD_WORK": "разъезды"}
VERSION = 2        # состав записи: старые записи один раз загружаются заново


def place(v):
    """Город места работы. area у hh.ru - регион публикации, он может быть другим."""
    a = v.get("address") or {}
    return (a.get("city") or "").strip() or (v.get("area") or {}).get("name", "")


def text_years(body, exp):
    """Сколько лет опыта просят в тексте, если это меньше, чем в карточке. Иначе 0."""
    y = [int(x[1] or x[2]) for c, l in lines(body) if c not in ("offer", "about", "plus") for x in YEARS.finditer(l)]
    top = max(y) if y else 0
    return top if 2 <= top < CARD.get(exp, 0) else 0


def record(v, today, keep_text=False):
    name = lambda k: (v.get(k) or {}).get("name", "")
    body = text(v.get("description")); blocks = {}
    for c, l in lines(body):
        blocks[c] = blocks.get(c, "") + "\n" + l
    req = tag(blocks.get("req", "")); keys = [k["name"] for k in v.get("key_skills") or []]
    r = {"title": v["name"], "url": v.get("alternate_url") or "https://hh.ru/vacancy/%s" % v["id"], "employer": name("employer"),
         "city": place(v), "exp": name("experience"), "level": level(v["name"], name("experience")),
         "role": role(v["name"], [str(x["id"]) for x in v.get("professional_roles") or []]),
         "pay": pay(v.get("salary_range") or v.get("salary")), "has_req": "req" in blocks, "req": sorted(req),
         "plus": sorted(tag(blocks.get("plus", "")) - req), "all": sorted(tag(body + "\n" + "\n".join(keys))),
         "fmt": [FORMAT[f["id"]] for f in v.get("work_format") or [] if f.get("id") in FORMAT],
         "text_exp": text_years(body, name("experience")), "by_exp": not NAMED.search(v["name"]), "v": VERSION,
         "no_keys": not keys, "published": (v.get("published_at") or "")[:10], "seen": today, "closed": None}
    if keep_text:
        r["text"] = body
    return r


def wanted(v):
    return bool(IS_ANALYST.search(v["name"])) and not BAD_TITLE.search(v["name"]) and not BAD_EMPLOYER.search((v.get("employer") or {}).get("name", ""))


# ---------- база ----------
def load():
    if os.path.exists(BASE):
        with open(BASE, encoding="utf-8") as f:
            return json.load(f)
    return {"items": {}, "runs": []}


def write(path, s):
    """Сначала во временный файл: если компьютер выключится, база не испортится."""
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(s)
    os.replace(path + ".tmp", path)


def save(db):
    write(BASE, json.dumps(db, ensure_ascii=False))


def build(db, error=None):
    ok = [r for r in db["runs"] if not r.get("error")]
    last = ok[-1] if ok else None
    rows = [[i, r["title"], r["employer"], r["city"], r["level"], r["role"], r["exp"], r["pay"], r["req"], r["plus"], r["all"],
             int(r["has_req"]), r["published"], r["seen"], r["closed"], int(r["no_keys"]),
             int(bool(last) and r.get("added_at") == last["at"]), int(bool(last) and r.get("closed_at") == last["at"]),
             ", ".join(r.get("fmt") or []), r.get("text_exp", 0), int(r.get("by_exp", False))] for i, r in db["items"].items()]
    emps = None
    if not cards():             # без названий, номеров и работодателей: только то, что нужно для расчётов
        count = {}
        for r in db["items"].values():
            count[r["employer"]] = count.get(r["employer"], 0) + 1
        emps = sorted(count.items(), key=lambda x: (-x[1], x[0]))[:10]
        for n, x in enumerate(sorted(rows, key=lambda x: (x[12], x[4], x[5]))):
            t = x[1].lower()
            x[0], x[1], x[2] = n, "старший" if re.search("старш|ведущ|главн", t) else "senior" if "senior" in t else "", "Сбер" if "сбер" in x[2].lower() else ""
            x[16] = x[17] = x[19] = 0
        rows.sort(key=lambda x: x[0])
    data = {"cloud": CLOUD, "cards": cards(), "emps": emps, "updated": ok[-1]["at"] if ok else None, "last": last, "prev": ok[-2]["at"] if len(ok) > 1 else None, "runs": ok[1:][-14:], "error": error,
            "started": ok[0]["at"][:10] if ok else None, "skills": [[n, t] for n, t, _, _ in SKILLS], "rows": rows}
    write(SITE, "window.HH=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";")


def plural(n, one, few, many):
    a, b = n % 100, n % 10
    return "%d %s" % (n, many if 10 < a < 20 else one if b == 1 else few if 1 < b < 5 else many)


def update():
    env = read_env(); hh = HH(env); db = load(); items = db["items"]
    now = dt.datetime.now(); today = now.date().isoformat(); stamp = now.isoformat(timespec="milliseconds"); keep = env.get("KEEP_TEXT") == "1"
    print("Ищу вакансии на hh.ru")
    found = {}
    for rid in list(CORE) + NEAR:
        for e in EXPERIENCE:
            for v in hh.search({"industry": "43", "professional_role": rid, "experience": e}):
                found[str(v["id"])] = v
    for v in hh.search({"industry": "43", "text": "аналитик", "search_field": "name"}):
        found[str(v["id"])] = v
    good = {i for i, v in found.items() if wanted(v)}
    todo = [i for i in good if i not in items]
    print("Подходящих открытых: %d, из них новых: %d" % (len(good), len(todo)))
    old = [i for i in good if i in items and items[i].get("v") != VERSION]
    if old:
        print("Записей старого образца: %d, загружаю их заново, это один раз" % len(old))
    new, fresh, gone = 0, [], []
    try:
        for n, i in enumerate(todo, 1):
            v = hh.get("/vacancies/" + i)
            if v:
                items[i] = record(v, today, keep); items[i]["added_at"] = stamp; new += 1; fresh.append(items[i])
            if n % 50 == 0:
                print("  загружено %d из %d" % (n, len(todo))); save(db)
        for n, i in enumerate(old, 1):       # дата появления и отметка о закрытии сохраняются
            v = hh.get("/vacancies/" + i)
            if v and v.get("name"):
                was = items[i]; items[i] = record(v, today, keep)
                items[i].update({k: was[k] for k in ("seen", "closed", "added_at", "closed_at") if k in was})
            if n % 50 == 0:
                print("  обновлено %d из %d" % (n, len(old))); save(db)
        back = closed = 0
        for i in good:                       # снова открыли
            if items.get(i, {}).get("closed"):
                items[i]["closed"] = None; back += 1
        for i, r in items.items():           # пропала из поиска: уточняем, закрыта ли
            if not r["closed"] and i not in found:
                v = hh.get("/vacancies/" + i)
                if v is None or v.get("archived"):
                    r["closed"] = today; r["closed_at"] = stamp; r.pop("text", None); closed += 1; gone.append(r)
    finally:
        save(db)
    db["runs"].append({"at": stamp, "new": new, "closed": closed, "back": back,
                       "open": sum(not r["closed"] for r in items.values())})
    if CLOUD:                   # на публичном сайте закрытые остаются на 30 дней, без списка вакансий не хранятся
        edge = (now.date() - dt.timedelta(days=30)).isoformat()
        db["items"] = {i: r for i, r in items.items() if not r["closed"] or cards() and r["closed"] >= edge}
    save(db); build(db)
    if CLOUD:                   # журнал GitHub виден всем, поэтому без названий
        print("Готово. Новых: %d, закрылось: %d, открыто: %d" % (new, closed, db["runs"][-1]["open"])); return
    print("\n+%s с прошлого обновления" % plural(new, "новая вакансия", "новые вакансии", "новых вакансий"))
    for r in fresh[:20]:
        print("   + %s, %s" % (r["title"], r["employer"]))
    if new > 20:
        print("   и ещё %d, все на сайте" % (new - 20))
    if closed:
        print("Закрылось: %d" % closed)
        for r in gone[:10]:
            print("   - %s, %s" % (r["title"], r["employer"]))
    print("Открыто сейчас: %d" % db["runs"][-1]["open"])


# ---------- расписание Windows ----------
def install(at):
    if os.name != "nt":
        print("Это не Windows. Добавьте строку в crontab -e:\n%s %s * * * cd '%s' && '%s' monitor.py --auto" % (at[3:], at[:2], HERE, sys.executable)); return
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe"); exe = exe if os.path.exists(exe) else sys.executable
    path = p_("data", "task.xml")
    with open(path, "w", encoding="utf-16") as f:
        f.write(task_xml(at, exe))
    r = subprocess.run(["schtasks", "/Create", "/F", "/TN", JOB, "/XML", path], capture_output=True)
    os.remove(path)
    if r.returncode:
        raise Stop("Windows не создал задание: " + decode(r.stderr))
    print("Готово: сбор будет запускаться каждый день в %s.\nЕсли компьютер был выключен, сбор пройдёт после включения." % at)


def decode(b):
    try:
        return b.decode("utf-8").strip()
    except UnicodeDecodeError:
        return b.decode("cp866", "replace").strip()


def task_xml(at, exe):
    start = dt.date.today().isoformat() + "T" + at + ":00"
    return """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Ежедневный сбор вакансий hh.ru</Description></RegistrationInfo>
  <Triggers><CalendarTrigger><StartBoundary>%s</StartBoundary><Enabled>true</Enabled><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger></Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><StartWhenAvailable>true</StartWhenAvailable><RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable><Enabled>true</Enabled><ExecutionTimeLimit>PT1H</ExecutionTimeLimit></Settings>
  <Actions Context="Author"><Exec><Command>%s</Command><Arguments>"%s" --auto</Arguments><WorkingDirectory>%s</WorkingDirectory></Exec></Actions>
</Task>""" % (start, escape(exe), escape(os.path.abspath(__file__)), escape(HERE))


def main(argv):
    global CLOUD
    CLOUD = "--cloud" in argv
    auto = "--auto" in argv
    os.makedirs(p_("data"), exist_ok=True)
    if CLOUD:
        try:
            update(); return 0
        except Stop as e:
            print("Остановилась: %s" % e); return 1
    if auto:
        sys.stdout = sys.stderr = open(LOG, "a", encoding="utf-8", buffering=1); print("\n" + dt.datetime.now().isoformat(timespec="minutes"))
    try:
        if "--install" in argv:
            at = (argv[argv.index("--install") + 1:] or ["10:00"])[0]
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
                raise Stop("Время пишется так: 10:00")
            install(at); build(load()); return 0
        if "--uninstall" in argv:
            subprocess.run(["schtasks", "/Delete", "/F", "/TN", JOB]); build(load()); return 0
        if "--rebuild" in argv:
            build(load())
        else:
            update()
    except Stop as e:
        print("\nОстановилась: %s" % e)
        if not {"--install", "--uninstall"} & set(argv):
            build(load(), str(e))
        return 1
    except Exception:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        print("\nНеожиданная ошибка. Подробности в файле data/log.txt, ключей в нём нет.")
        if not {"--install", "--uninstall"} & set(argv):
            build(load(), "Неожиданная ошибка, подробности в data/log.txt.")
        return 1
    if not auto:
        webbrowser.open("file:///" + INDEX.replace(os.sep, "/").lstrip("/"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
