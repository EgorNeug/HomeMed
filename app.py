"""HomeMed: интерфейс сайта. Streamlit выполняет файл заново при действиях пользователя."""
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote
import re
import base64
import pandas as pd
import streamlit as st
import database as db
import notifications as mail

# Настраиваем страницу до вывода любых элементов.
st.set_page_config(page_title='HomeMed', layout='wide', initial_sidebar_state='expanded')
# Небольшой CSS отвечает только за внешний вид, а не за работу программы.
st.markdown('''<style>
.stApp {background:#f6f5f0; color:#243b35;}
[data-testid="stSidebar"] {background:#eeefe8; border-right:1px solid #dce1d8;}
[data-testid="stHeader"] {background:#f6f5f0;}
.block-container {max-width:1250px; padding-top:2.5rem; padding-bottom:2rem;}
h1,h2,h3 {font-family:Georgia,serif!important; color:#23473d!important;}
[data-testid="stMetric"] {background:#fff; border:1px solid #e2e5dc; border-radius:10px; padding:16px;}
[data-testid="stMetricValue"] {font-family:Georgia,serif; color:#23473d;}
.stButton button[kind="primary"],.stFormSubmitButton button[kind="primary"] {background:#32665c; color:white; border:1px solid #32665c;}
.stButton button,.stFormSubmitButton button {border-radius:7px;}
.stTabs [data-baseweb="tab-list"] {gap:18px;}
.stTabs [aria-selected="true"] {color:#32665c!important; font-weight:600;}
.stTabs [data-baseweb="tab-highlight"] {background:#32665c;}
.hero {padding:25px 30px; background:linear-gradient(110deg,#e8ebe2,#f4f2eb); border-radius:12px; margin-bottom:20px;}
.hero h1 {font-size:clamp(2.6rem,6vw,4.7rem); margin:0; line-height:1.12;}
.hero small {letter-spacing:2px; color:#546b60;}
.hero p {max-width:560px; margin:10px 0 0; color:#40534b;}
</style>''', unsafe_allow_html=True)

# Создаем таблицы и читаем исходный справочник. Excel не изменяется.
db.init_db()
@st.cache_data
def load_catalog():
    return pd.read_excel(Path(__file__).with_name('HomeMed_clean.xlsx')).fillna('')

try:
    catalog = load_catalog()
    records = {str(row['Название']): row for row in catalog.to_dict('records')}
except Exception:
    st.error('Не удалось открыть HomeMed_clean.xlsx. Проверьте, что файл находится рядом с app.py.')
    st.stop()


def banner():
    # Верхняя часть страницы повторяет спокойную зеленую палитру макета.
    photo = base64.b64encode(Path(__file__).with_name('banner.jpg').read_bytes()).decode()
    st.markdown(f'''<div class="hero" style="background-image:linear-gradient(90deg,#e8ebe2 0%,#e8ebe2 48%,transparent 78%),url(data:image/jpeg;base64,{photo});background-size:cover,auto 100%;background-position:center,right;background-repeat:no-repeat;"><small>ДОМАШНЯЯ АПТЕЧКА ПОД КОНТРОЛЕМ</small><h1>HomeMed</h1><p>Учитывайте запасы лекарств, проверяйте сроки годности и находите информацию в справочнике.</p></div>''', unsafe_allow_html=True)


def login():
    # Пока почта не подтверждена, пользователь не получает доступ к аптечке.
    banner()
    _, center, _ = st.columns([1,2,1])
    with center:
        with st.container(border=True):
            st.header('Вход в HomeMed')
            st.write('Введите почту. При первом входе будет создана пустая личная аптечка.')
            address = st.text_input('Электронная почта', max_chars=254).strip().lower()
            valid = bool(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', address))
            if st.button('Получить код', type='primary', disabled=not valid):
                try:
                    if mail.request_code(address):
                        st.session_state['pending_email'] = address
                        st.success('Код отправлен. Проверьте почту и папку «Спам».')
                    else:
                        st.warning('Слишком много запросов. Попробуйте позже.')
                except Exception:
                    st.error('Не удалось отправить письмо. Проверьте настройки SMTP на сервере.')
            if st.session_state.get('pending_email') == address:
                with st.form('verify'):
                    code = st.text_input('Код из письма', max_chars=6)
                    if st.form_submit_button('Войти', type='primary'):
                        uid = mail.verify_code(address, code.strip()) if re.fullmatch(r'\d{6}', code.strip()) else None
                        if uid:
                            st.session_state.clear()
                            st.session_state['uid'] = uid
                            st.rerun()
                        else:
                            st.error('Код неверен, истек или исчерпаны попытки.')
            st.caption('Код действует 10 минут. Пароль от вашей почты не требуется.')


def add_form(uid, key, name=None):
    # Форма добавляет отдельную партию. Срок и остаток вводит сам владелец.
    with st.form(key):
        selected = name if name is not None else st.selectbox('Название лекарства', list(records))
        expiry = st.date_input('Срок годности', date.today()+timedelta(days=90), min_value=date(1990,1,1), max_value=date(2100,12,31), format='DD.MM.YYYY')
        quantity = st.number_input('Количество упаковок', min_value=1, max_value=1000, value=1)
        if st.form_submit_button('Добавить в аптечку', type='primary'):
            db.add_med(uid, selected, expiry, quantity)
            st.session_state['message'] = 'Лекарство добавлено.'
            st.rerun()


def pharmacy(name):
    # Пока это обычная поисковая ссылка, а не подключенная партнерская программа.
    return 'https://apteka.ru/search/?q=' + quote(name)


def status(med):
    # Сегодняшний день выделяем отдельно, просроченное исключаем из поиска.
    left = db.remaining(med)
    if left < 0:
        return 'Просрочено', 'red'
    if left == 0:
        return 'Истекает сегодня', 'orange'
    if left <= 30:
        return f'Осталось {left} дн.', 'orange'
    return f'Годен · {left} дн.', 'green'


def safe_text(value):
    # Данные справочника выводим как обычный текст, не исполняя HTML.
    st.text(str(value))


# Проверяем авторизацию при каждом обновлении страницы.
uid = st.session_state.get('uid')
user = db.profile(uid) if uid else None
if not user:
    login()
    st.stop()

# Боковая панель содержит профиль, форму добавления и выход.
with st.sidebar:
    st.title('HomeMed')
    st.caption(user['email'])
    with st.expander('Профиль пациента', expanded=False):
        with st.form('profile'):
            age = st.number_input('Возраст (лет)', 0, 100, int(user['age']))
            weight = st.number_input('Вес (кг)', 3.0, 200.0, float(user['weight']))
            sexes = ['Мужской','Женский']
            sex = st.radio('Пол', sexes, index=sexes.index(user['sex']))
            if st.form_submit_button('Сохранить профиль'):
                db.save_profile(uid, age, weight, sex, user['enabled'], [int(x) for x in user['days'].split(',') if x])
                st.rerun()
    with st.expander('Добавить лекарство', expanded=True):
        add_form(uid, 'sidebar_add')
    if st.button('Выйти'):
        st.session_state.clear()
        st.rerun()

banner()
if st.session_state.get('message'):
    st.success(st.session_state.pop('message'))
meds = db.get_meds(uid)
active = [m for m in meds if m['quantity'] > 0]
expired = [m for m in active if db.remaining(m)<0]
soon = [m for m in active if 0<=db.remaining(m)<=30]
valid_meds = [m for m in active if db.remaining(m)>0]
loss = sum(float(records[m['name']]['цена(руб)'] or 0)*m['quantity'] for m in expired if m['name'] in records)

inventory, search, reference, settings = st.tabs(['Моя аптечка','Поиск по симптомам','Справочник','Настройки'])
with inventory:
    # Метрики автоматически меняются при любом изменении аптечки.
    a,b,c = st.columns(3)
    a.metric('Лекарств в аптечке (партий)', len(active))
    b.metric('Скоро истекают', len(soon))
    c.metric('Просрочено', len(expired))
    st.caption(f'Оценка потерь по ценам справочника: {loss:,.0f} руб. Цена условно считается ценой упаковки.')
    left,right = st.columns([1.5,1])
    with left:
        st.subheader('Моя аптечка')
        if not meds:
            st.info('Ваша аптечка пока пуста. Добавьте первое лекарство в боковом меню.')
        else:
            query = st.text_input('Поиск в аптечке', key='inventory_query')
            filt = st.selectbox('Статус', ['Все','Просрочено','Скоро истекают','Годен','Нет в наличии'])
            for med in meds:
                days = db.remaining(med)
                group = 'Нет в наличии' if med['quantity']==0 else 'Просрочено' if days<0 else 'Скоро истекают' if days<=30 else 'Годен'
                if query.casefold() not in med['name'].casefold() or (filt!='Все' and group!=filt):
                    continue
                label,color = status(med)
                with st.container(border=True):
                    x,y = st.columns([2,1])
                    x.markdown('**'+med['name']+'**')
                    x.caption(f"До {date.fromisoformat(med['expiry']).strftime('%d.%m.%Y')} · {med['quantity']} уп.")
                    y.markdown(f':{color}[{label}]')
                    if days<0:
                        st.caption('Не использовать: срок годности истек.')
                    if days<=30 or med['quantity']==0:
                        st.link_button('Найти замену', pharmacy(med['name']))
                    with st.expander('Изменить остаток или удалить'):
                        with st.form(f"edit_{med['id']}"):
                            qty = st.number_input('Упаковок', 0, 1000, med['quantity'])
                            if st.form_submit_button('Сохранить остаток'):
                                db.update_quantity(uid, med['id'], qty)
                                st.rerun()
                        if st.button('Удалить запись', key=f"del_{med['id']}"):
                            db.delete_med(uid, med['id'])
                            st.rerun()
    with right:
        with st.container(border=True):
            st.subheader('Уведомления')
            if not soon and not expired:
                st.caption('Нет записей с истекающим или истекшим сроком.')
            for med in expired+soon:
                label,color = status(med)
                st.write(med['name'])
                st.markdown(f':{color}[{label}]')
            st.caption('Почтовые напоминания можно включить в настройках.')
        with st.container(border=True):
            st.subheader('Справочник лекарств')
            st.write(f'{len(records)} препаратов в справочнике.')
            st.caption('Для поиска по названию или симптомам воспользуйтесь вкладками выше.')

with search:
    st.header('Поиск по симптомам')
    st.caption('Поиск совпадений в учебном справочнике, а не назначение лечения.')
    symptom = st.text_input('Введите симптом', placeholder='Например, головная боль')
    if symptom.strip():
        matches = sorted({m['name'] for m in valid_meds if m['name'] in records and symptom.strip().casefold() in str(records[m['name']]['Симптомы']).casefold()})
        if not matches:
            st.info('Совпадений среди имеющихся непросроченных записей нет.')
        for name in matches:
            row = records[name]
            with st.container(border=True):
                st.subheader(name)
                safe_text(row['Симптомы'])
                try:
                    if user['age'] < float(row['мин. Возраст (лет)']):
                        st.error('Возраст ниже указанного в справочнике. Не используйте этот результат для выбора лечения.')
                except (ValueError,TypeError):
                    st.warning('Возрастное ограничение не определено.')
                safe_text(row['памятка'])
                st.caption('Сверьте сведения с актуальной инструкцией конкретной упаковки. Дозировка не рассчитывается для реальных препаратов.')
    if user['sex']=='Женский' and 16<=user['age']<=50:
        st.info('При беременности и грудном вскармливании необходима консультация специалиста перед приемом лекарств.')
    with st.expander('Учебный калькулятор (вымышленный препарат)'):
        st.write('Только демонстрация арифметики, не медицинская рекомендация.')
        fixed = st.checkbox('Фиксированная учебная величина')
        if user['age']<6:
            st.warning('Возрастная проверка условного примера не пройдена.')
        else:
            result = min(user['weight']*4,250) if not fixed and user['weight']<45 else 250
            st.write(f'Условный результат: {result:g} мг; отношение к 100 мг: {result/100:g} условных единиц.')

with reference:
    st.header('Справочник')
    q = st.text_input('Поиск по названию', key='reference_query')
    for name,row in records.items():
        if q.casefold() in name.casefold():
            with st.expander(name):
                safe_text(row['Симптомы'])
                safe_text(row['памятка'])
                st.caption(f"Форма: {row['Формат выпуска']} · Цена по справочнику: {row['цена(руб)']} руб.")
                add_form(uid, 'ref_'+name, name)

with settings:
    st.header('Настройки уведомлений')
    st.write('Подтвержденная почта: '+user['email'])
    with st.form('settings'):
        enabled = st.checkbox('Получать письма', value=bool(user['enabled']))
        days = st.multiselect('За сколько дней напоминать', [30,7,1], default=[int(x) for x in user['days'].split(',') if x])
        if st.form_submit_button('Сохранить настройки', type='primary'):
            db.save_profile(uid,user['age'],user['weight'],user['sex'],enabled,days)
            st.session_state['message']='Настройки сохранены.'
            st.rerun()
    if st.button('Отправить тестовое письмо'):
        try:
            if mail.test_email(uid,user['email']):
                st.success('Письмо передано почтовому серверу. Проверьте входящие и спам.')
            else:
                st.warning('Тестовое письмо можно отправлять раз в минуту.')
        except Exception:
            st.error('Не удалось отправить письмо. Проверьте SMTP.')
    st.caption('Ежедневные письма работают только при настроенном планировщике на сервере. В письмах не указываются названия лекарств.')

st.divider()
st.caption('HomeMed — учебный информационный сервис. Справочник не прошел медицинскую валидацию. Перед применением препаратов ознакомьтесь с официальной инструкцией и проконсультируйтесь со специалистом.')
