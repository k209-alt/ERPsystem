import telebot
import sqlite3
import os
import re
import threading
import time
import logging
import base64
import requests
from datetime import datetime, timedelta
from collections import defaultdict
from io import BytesIO
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove, KeyboardButton
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.units import mm
from telebot import types
from dotenv import load_dotenv
from app import app  # Flask


# Загрузка переменных окружения
load_dotenv()

# === НАСТРОЙКА БОТОВ ===
try:
    bot = telebot.TeleBot(os.getenv('MAIN_BOT_TOKEN'))
    botadd = telebot.TeleBot(os.getenv('ADD_BOT_TOKEN'))
    botsell = telebot.TeleBot(os.getenv('SELL_BOT_TOKEN'))
    botswb = telebot.TeleBot(os.getenv('SEARCH_BARCODE_BOT_TOKEN'))
    botswn = telebot.TeleBot(os.getenv('SEARCH_NAME_BOT_TOKEN'))
except Exception as e:
    print(f"Ошибка инициализации ботов: {e}")
    exit(1)

CALLBACK_PREFIXES = {
    'tariff_select': 'ts_',      # Выбор тарифа
    'payment_method': 'pm_',     # Выбор метода оплаты
    'renew_tariff': 'rt_',       # Продление тарифа
    'cancel': 'cancel_'          # Отмена
}

# База данных пользователей
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
ASSETS_DIR = os.path.join(BASE_DIR, 'assets')
FONTS_DIR = os.path.join(BASE_DIR, 'fonts')

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(ASSETS_DIR, exist_ok=True)
os.makedirs(FONTS_DIR, exist_ok=True)

USER_DB = os.path.join(DATA_DIR, 'users.sqlite')
LOGO_PATH = os.path.join(ASSETS_DIR, 'logo.jpg')
ROBOTO_REGULAR_PATH = os.path.join(FONTS_DIR, 'Roboto-Regular.ttf')
ROBOTO_BOLD_PATH = os.path.join(FONTS_DIR, 'Roboto-Bold.ttf')

# Временное хранилище
user_states = {}
pending_requests = {}
current_receipts_main = defaultdict(list)
current_receipts_meta_main = defaultdict(dict)
current_receipts_add = defaultdict(list)
current_receipts_meta_add = defaultdict(dict)
current_receipts_sell = defaultdict(list)
current_receipts_meta_sell = defaultdict(dict)
discount_sessions = {}
user_languages = {}
payment_sessions = {}

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(BASE_DIR, 'erp_system.log')),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# === ПРОМОКОДЫ ===
OWNER_ID = 7904906510  # <-- сюда вставь свой Telegram ID
ACTIVE_PROMOCODES = {
    'FOYDA1': {
        'description': 'Акция на оборудование',
        'active': True
    }
}

user_promocode_states = {}  # временное хранилище для этапов промо


# Конфигурация тарифов с лимитами персонала
TARIFFS = {
    'business_lite': {
        'name': 'Business Lite',
        'price': 298000,
        'workers_limit': 1,
        'features': [
            'Добавление нового товара',
            'Продажа товара', 
            'Чек с личным логотипом',
            'Все чеки за последние 10 дней',
            'До 1 работника'
        ],
        'bots_config': ['main']
    },
    'the_business': {
        'name': 'The Business',
        'price': 498000,
        'workers_limit': 5,
        'features': [
            'Добавление нового товара',
            'Продажа товара',
            'Чек с личным логотипом',
            'Все чеки за последние 10 дней',
            'Поиск товара по штрих-коду',
            'Поиск товара по имени',
            'До 3 работников'
        ],
        'bots_config': ['main', 'sell', 'search_barcode', 'search_name']
    },
    'business_plus': {
        'name': 'Business+',
        'price': 599000,
        'workers_limit': 7,
        'website': True,
        'features': [
            'Добавление нового товара',
            'Продажа товара',
            'Чек с личным логотипом',
            'Все чеки за последние 10 дней',
            'Поиск товара по штрих-коду',
            'Поиск товара по имени',
            'Отдельный сайт для кассы',
            'До 3 работников'
        ],
        'bots_config': ['main', 'search_barcode', 'search_name']
    },
    'business_pro': {
        'name': 'Business pro',
        'price': 798000,
        'workers_limit': 7,
        'features': [
            'Добавление нового товара',
            'Продажа товара',
            'Чек с личным логотипом',
            'Все чеки за последние 10 дней',
            'Поиск товара по штрих-коду',
            'Поиск товара по имени',
            'Бот для добавления товаров',
            'Бот для продавцов',
            'До 7 работников'
        ],
        'bots_config': ['main', 'add', 'sell', 'search_barcode', 'search_name']
    },
    'business_premium': {
        'name': 'Business premium',
        'price': 998000,
        'workers_limit': 15,
        'website': True,
        'features': [
            'Добавление нового товара',
            'Продажа товара',
            'Чек с личным логотипом',
            'Все чеки за последние 10 дней',
            'Поиск товара по штрих-коду',
            'Поиск товара по имени',
            'Бot для добавления товаров',
            'Бot для продавцов',
            'Отдельный сайт для кассы',
            'До 15 работников'
        ],
        'bots_config': ['main', 'add', 'sell', 'search_barcode', 'search_name']
    }
}



# Тексты на разных языках
# === ERP Bot Full Dictionaries (RU + UZ, Professional, ~500 lines) ===

TEXTS = {
    'ru': {
        'welcome': "Привет, бот запущен.",
        'access_denied': "❌ Сначала зарегистрируйтесь через /start",
        'role_owner': "👨‍💼 владелец бизнеса",
        'role_worker': "👷‍♂️ работник",
        'enter_code': "❌ Этот бот не для вас. Введите правильный код.",
        'code_correct': "✅ Код верный! Теперь вы можете пользоваться ботом.",
        'enter_barcode': "Введите штрих-код товара:",
        'product_exists': "⚠️ В базе уже есть товар:\nНазвание: {name}\nШтрих-код: {product_id}\nКоличество: {quantity}\n\nВведите, на сколько увеличить количество:",
        'enter_name': "Введите название товара:",
        'enter_quantity': "Введите количество товара:",
        'enter_price': "Введите цену товара:",
        'no_permission_delete': "У вас недостаточно прав чтобы удалить товар",
        'quantity_updated': "✅ Количество товара обновлено: {old} → {new}",
        'product_added': "✅ Товар '{name}' добавлен в базу.",
        'no_receipts': "❌ Чеки за последние 10 дней отсутствуют.",
        'receipts_list': "🧾 Чеки за последние 10 дней:\n\n",
        'receipt_item': "Чек №{id} — {date}\nИтого: {total:,} so'm\n\n",
        'sale_started': "Начата новая продажа. Введите ID товара или /stop",
        'sale_already': "У вас уже есть незавершённая продажа. Завершите её /stop или продолжайте.",
        'discount_set': "✅ Скидка на чек {value} установлена.\nПодитог: {subtotal:,}\nСкидка: {discount:,}\nИтог: {total:,}",
        'discount_error': "❌ Ошибка: введите корректную скидку (`10%` или `5000`).",
        'product_not_found': "❌ Товар не найден.",
        'product_sold': "✅ {name} по {price:,} so'm {discount}",
        'empty_receipt': "❌ Чек пуст",
        'receipt_created': "✅ Чек №{id} создан. Итог: {total:,} so'm",
        'search_barcode': "введите штрих-код",
        'product_found': "📦 Товар найден!\nИмя: {name}\nШтрих-код: {code}\nЦена: {price} UZS\nКоличество: {quantity}",
        'product_not_found_barcode': "❌ Товар с таким штрих-кодом не найден.",
        'search_name': "Введите часть имени товара",
        'products_found': "📦 Найденные товары:\n\n",
        'product_item': "— Имя: {name}\n   Штрих-код: {code}\n   Цена: {price} UZS\n   Количество: {quantity}\n\n",
        'product_not_found_name': "❌ Товар с таким именем не найден.",
        'enter_discount_barcode': "Введите штрих-код товара для установки скидки:",
        'enter_discount_percent': "Введите размер скидки в % (например 15):",
        'enter_discount': "Введите скидку (например 15%, или 5000)",
        'discount_saved': "✅ Скидка {percent}% сохранена для товара {product_id}",
        'increase_product': "Введите ID товара, количество которого нужно увеличить:",
        'enter_increase_amount': "Введите на сколько увеличить товар с ID {id}:",
        'quantity_increased': "✅ Количество товара '{name}' увеличено до {quantity} шт.",
        'choose_language': "🌐 Выберите язык / Tilni tanlang:",
        'language_set': "✅ Язык изменен на {language}",
        'multiple_products': "Найдено несколько, выберите:",
        'not_registered': "❌ Сначала зарегистрируйтесь через /start",
        'company_not_found': "❌ Компания не найдена",
        'tariff_not_available': "❌ Эта функция недоступна в вашем тарифе",
        'payment_info': "💳 Оплата тарифа: {tariff_name}\nСумма: {amount:,} сум\n\nВыберите способ оплаты:",
        'payment_success': "✅ Платеж успешно завершен!\nТариф активирован до: {end_date}",
        'payment_canceled': "❌ Платеж отменен",
        'subscription_expired': "❌ Ваша подписка закончилась\nДля продления используйте /pay",
        'trial_reminder': "⏰ Пробный период заканчивается {end_date}\nДля продления используйте /pay",
        'payment_methods': "💳 Выберите способ оплата:",
        'payment_processing': "⏳ Платеж обрабатывается...",
        'payment_completed': "✅ Платеж завершен успешно!",
        'contact_support': "📞 Свяжитесь с поддержкой для завершения платежа",
        'choose_tariff': "🎯 Выберите тариф:",
        'select_tariff_first': "❌ Сначала выберите тариф через /start",
        'welcome_message': "👋 Добро пожаловать в ERP систему!",
        'choose_role': "Выберите вашу роль (владелец или работник):",
        'enter_company_name': "Введите имя вашей компании:",
        'company_exists': "❌ Компания с таким именем уже существует!",
        'enter_password': "Введите пароль для компании:",
        'registration_complete': "✅ Регистрация завершена!",
        'add_logo_prompt': "🎨 Хотите добавить логотип для компании?",
        'logo_saved': "✅ Логотип сохранен!",
        'logo_error': "❌ Ошибка при сохранении логотипа",
        'worker_waiting_approval': "⏳ Ожидайте подтверждения администратора",
        'owner_approval_request': "👤 Пользователь {user_id} хочет присоединиться к вашей компании. Разрешить? (да/нет)",
        'access_granted': "✅ Доступ предоставлен!",
        'access_denied_owner': "❌ Доступ отклонен",
        'invalid_password': "❌ Неверный пароль",
        'skip': "Пропустить",
        'send_logo': "📷 Отправьте изображение логотипа (JPEG или PNG)",
        'send_image_only': "Пожалуйста, отправьте изображение",
        'logo_skipped': "Хорошо! Вы всегда можете добавить логотип позже командой /set_logo",
        'invalid_tariff': "Неверный тариф",
        'registration_cancelled': "Регистрация отменена",
        'retry': "Попробовать снова",
        'cancel': "Отмена",
        'no_pending_requests': "Нет активных запросов",
        'current_tariff': "Ваш текущий тариф",
        'trial_until': "Пробный период до",
        'subscription_until': "Подписка до",
        'receipt': "Чек",
        'date': "Дата",
        'subtotal': "Подитог",
        'discount': "Скидка",
        'total': "Итого",
        'thank_you': "Спасибо за покупку!",
        'return_policy': "Возврат в течение 10 дней",
        'bot_ready': "Бот готов к работе! Используйте команды для управления.",
        'tariff_selected': "Выбран тариф",
        'price': "Цена",
        'sum_month': "сум/месяц",
        'choose_option': "Выберите опцию",
        'pay_now': "Оплатить сейчас",
        'tariff_info_not_found': "Информация о тарифе не найдена",
        'status': "Статус",
        'active': "Активен",
        'inactive': "Неактивен",
        'available_features': "Доступные функции",
        'activate_with_pay': "Активируйте с помощью /pay",
        'payment_history': "История платежей",
        'payment_history_empty': "История платежей пуста",
        'amount': "Сумма",
        'sum': "сум",
        'method': "Метод",
        'subscription_ends': "Ваша подписка заканчивается",
        'ends_on': "Заканчивается",
        'renewal_price': "Цена продления",
        'use_pay_to_renew': "Используйте /pay для продления",
        'error': "Ошибка",
        'product_id_error': "Ошибка ID товара",
        'receipt_error': "Ошибка при получении чеков",
        'not_your_receipt': "Это не ваш чек",
        'sold': "продан",
        'last_sold': "последний продан",
        'payment_processed': "Платеж обработан",
        'workers_limit_reached': "❌ Достигнут лимит работников для вашего тарифа. Максимум: {limit}",
        'tariff_activated': "✅ Тариф '{tariff_name}' активирован!",
        'choose_payment_method': "💳 Выберите способ оплаты для тарифа '{tariff_name}':",
        'enter_number': "Пожалуйста, введите число",
        'subscription_active': "✅ Ваша подписка активна",
        'days_left': "Осталось дней",
        'renew_now': "Продлить сейчас",
        'change_tariff': "Сменить тариф",
        'renewal_success': "✅ Подписка успешно продлена до {end_date}",
        'renewal_option': "🔄 Продление подписки",
        'new_search': "🔍 Новый поиск",
        'want_new_search': "Хотите выполнить новый поиск?",
        'help_barcode_bot': "🔍 *Бот поиска по штрих-коду*\n\nКоманды:\n/start - Начать работу\n/search - Поиск товара по штрих-коду\n/help - Помощь\n\nПросто отправьте штрих-код товара, и бот найдет информацию о нем.",
        'help_name_bot': "🔍 *Бот поиска по имени*\n\nКоманды:\n/start - Начать работу\n/search - Поиск товара по имени\n/help - Помощь\n\nПросто отправьте название товара (или часть названия), и бот найдет все подходящие товары.",
        'workers': "Работники",
        'all_tariffs': "Все тарифы",
        'pay_subscription': "Оплатить подписку",
        'bot_registered': "✅ Бот успешно зарегистрирован!",
        'bot_already_registered': "✅ Вы уже зарегистрированы в этом боте!",
        'bot_access_denied': "❌ У вас нет доступа к этому боту",
        'main_bot_required': "❌ Сначала зарегистрируйтесь в основном боте /start",
        'auto_registration_success': "✅ Автоматическая регистрация выполнена!",
        'bot_registration_prompt': "🤖 Для использования этого бота требуется регистрация. Хотите зарегистрироваться?",
        'register_now': "Зарегистрироваться сейчас",
        'cancel_registration': "Отменить регистрацию",
        'database_error': "❌ Ошибка базы данных. Попробуйте позже.",
        'network_error': "❌ Ошибка сети. Проверьте соединение.",
        'unknown_error': "❌ Неизвестная ошибка. Обратитесь в поддержку.",
        'operation_cancelled': "❌ Операция отменена",
        'try_again': "🔄 Попробовать снова",
        'contact_admin': "👨‍💼 Свяжитесь с администратором",
        'feature_coming_soon': "🚀 Функция скоро будет доступна",
        'maintenance': "🔧 Проводятся технические работы",
        'server_overload': "⚠️ Сервер перегружен. Попробуйте позже",
        'invalid_input': "❌ Неверный ввод. Попробуйте еще раз.",
        'timeout_error': "⏰ Время ожидания истекло",
        'file_too_large': "📁 Файл слишком большой",
        'invalid_file_format': "❌ Неверный формат файла",
        'operation_success': "✅ Операция выполнена успешно",
        'processing': "⏳ Обработка...",
        'confirm_action': "❓ Подтвердите действие",
        'yes': "Да",
        'no': "Нет",
        'back': "Назад",
        'next': "Далее",
        'finish': "Завершить",
        'settings': "Настройки",
        'profile': "Профиль",
        'help': "Помощь",
        'support': "Поддержка",
        'about': "О программе",
        'version': "Версия",
        'update': "Обновить",
        'refresh': "Обновить",
        'delete': "Удалить",
        'edit': "Редактировать",
        'save': "Сохранить",
        'load_more': "Загрузить еще",
        'view_all': "Посмотреть все",
        'details': "Подробности",
        'summary': "Сводка",
        'statistics': "Статистика",
        'reports': "Отчеты",
        'export': "Экспорт",
        'import': "Импорт",
        'backup': "Резервная копия",
        'restore': "Восстановить",
        'notifications': "Уведомления",
        'security': "Безопасность",
        'privacy': "Конфиденциальность",
        'terms': "Условия",
        'logout': "Выйти"
    },
    'uz': {
        'welcome': "Salom, bot ishga tushdi.",
        'access_denied': "❌ Avval ro'yxatdan o'ting /start",
        'role_owner': "👨‍💼 biznes egasi",
        'role_worker': "👷‍♂️ ishchi",
        'enter_code': "❌ Bu bot siz uchun emas. To'g'ri kodni kiriting.",
        'code_correct': "✅ Kod to'g'ri! Endi botdan foydalanishingiz mumkin.",
        'enter_barcode': "Mahsulot shtrix-kodini kiriting:",
        'product_exists': "⚠️ Bazada allaqachon mavjud:\nNomi: {name}\nShtrix-kod: {product_id}\nMiqdor: {quantity}\n\nQancha oshirish kerakligini kiriting:",
        'enter_name': "Mahsulot nomini kiriting:",
        'enter_quantity': "Mahsulot miqdorini kiriting:",
        'enter_price': "Mahsulot narxini kiriting:",
        'no_permission_delete': "Mahsulotni o'chirish uchun ruxsatingiz yo'q",
        'quantity_updated': "✅ Mahsulot miqdori yangilandi: {old} → {new}",
        'product_added': "✅ '{name}' mahsuloti bazaga qo'shildi.",
        'no_receipts': "❌ So'nggi 10 kun uchun cheklar mavjud emas.",
        'receipts_list': "🧾 So'nggi 10 kun uchun cheklar:\n\n",
        'receipt_item': "Chek №{id} — {date}\nJami: {total:,} so'm\n\n",
        'sale_started': "Yangi savdo boshlandi. Mahsulot ID sini kiriting yoki /stop",
        'sale_already': "Sizda allaqachon yakunlanmagan savdo mavjud. Uni /stop bilan yakunlang yoki davom eting.",
        'discount_set': "✅ Chek uchun chegirma {value} belgilandi.\nSumma: {subtotal:,}\nChegirma: {discount:,}\nJami: {total:,}",
        'discount_error': "❌ Xato: to'g'ri chegirani kiriting (`10%` yoki `5000`).",
        'product_not_found': "❌ Mahsulot topilmadi.",
        'product_sold': "✅ {name} {price:,} so'm {discount}",
        'empty_receipt': "❌ Chek bo'sh",
        'receipt_created': "✅ Chek №{id} yaratildi. Jami: {total:,} so'm",
        'search_barcode': "shtrix-kodni kiriting",
        'product_found': "📦 Mahsulot topildi!\nNomi: {name}\nShtrix-kod: {code}\nNarx: {price} so'm\nMiqdor: {quantity}",
        'product_not_found_barcode': "❌ Bunday shtrix-kodli mahsulot topilmadi.",
        'search_name': "Mahsulot nomining bir qismini kiriting",
        'products_found': "📦 Topilgan mahsulotlar:\n\n",
        'product_item': "— Nomi: {name}\n   Shtrix-kod: {code}\n   Narx: {price} so'm\n   Miqdor: {quantity}\n\n",
        'product_not_found_name': "❌ Bunday nomli mahsulot topilmadi.",
        'enter_discount_barcode': "Chegirma qo'llash uchun mahsulot shtrix-kodini kiriting:",
        'enter_discount': "Chek uchun chegirmanii kiriting(masalan 15% yoki 5000)",
        'enter_discount_percent': "Chegirma foizini kiriting % (masalan 15):",
        'discount_saved': "✅ {product_id} mahsuloti uchun {percent}% chegirma saqlandi",
        'increase_product': "Miqdorini oshirmoqchi bo'lgan mahsulot ID sini kiriting:",
        'enter_increase_amount': "{id} ID li mahsulotni qancha oshirish kerakligini kiriting:",
        'quantity_increased': "✅ '{name}' mahsuloti miqdori {quantity} donaga oshirildi.",
        'choose_language': "🌐 Tilni tanlang / Выберите язык:",
        'language_set': "✅ Til {language} ga o'zgartirildi",
        'multiple_products': "Bir nechta topildi, tanlang:",
        'not_registered': "❌ Avval ro'yxatdan o'ting /start",
        'company_not_found': "❌ Kompaniya topilmadi",
        'tariff_not_available': "❌ Bu funksiya sizning tarifingizda mavjud emas",
        'payment_info': "💳 Tarif to'lovi: {tariff_name}\nSumma: {amount:,} so'm\n\nTo'lov usulini tanlang:",
        'payment_success': "✅ To'lov muvaffaqiyatli yakunlandi!\nTarif faollashtirildi: {end_date}",
        'payment_canceled': "❌ To'lov bekor qilindi",
        'subscription_expired': "❌ Obunangiz tugadi\nDavom ettirish uchun /pay dan foydalaning",
        'trial_reminder': "⏰ Sinov muddati tugaydi {end_date}\nDavom ettirish uchun /pay dan foydalaning",
        'payment_methods': "💳 To'lov usulini tanlang:",
        'payment_processing': "⏳ To'lov qayta islanmoqda...",
        'payment_completed': "✅ To'lov muvaffaqiyatli yakunlandi!",
        'contact_support': "📞 To'lovni yakunlash uchun qo'llab-quvvatlash xizmati bilan bog'laning",
        'choose_tariff': "🎯 Tarifni tanlang:",
        'select_tariff_first': "❌ Avval /start orqali tarifni tanlang",
        'welcome_message': "👋 ERP tizimiga xush kelibsiz!",
        'choose_role': "Rolingizni tanlang (egasi yoki xodim):",
        'enter_company_name': "Kompaniya nomini kiriting:",
        'company_exists': "❌ Bunday nomli kompaniya allaqachon mavjud!",
        'enter_password': "Kompaniya uchun parol kiriting:",
        'registration_complete': "✅ Ro'yxatdan o'tish yakunlandi!",
        'add_logo_prompt': "🎨 Kompaniya uchun logotip qo'shmoqchimisiz?",
        'logo_saved': "✅ Logotip saqlandi!",
        'logo_error': "❌ Logotipni saqlashda xatolik",
        'worker_waiting_approval': "⏳ Administrator tasdigini kuting",
        'owner_approval_request': "👤 {user_id} foydalanuvchi kompaniyangizga qo'shilmoqchi. Ruxsat berasizmi? (ha/yo'q)",
        'access_granted': "✅ Ruxsat berildi!",
        'access_denied_owner': "❌ Ruxsat rad etildi",
        'invalid_password': "❌ Noto'g'ri parol",
        'skip': "O'tkazib yuborish",
        'send_logo': "📷 Logotip rasmini yuboring (JPEG yoki PNG)",
        'send_image_only': "Iltimos, faqat rasm yuboring",
        'logo_skipped': "Yaxshi! Logotipni keyinroq /set_logo buyrug'i orqali qo'shishingiz mumkin",
        'invalid_tariff': "Noto'g'ri tarif",
        'registration_cancelled': "Ro'yxatdan o'tish bekor qilindi",
        'retry': "Qayta urinish",
        'cancel': "Bekor qilish",
        'no_pending_requests': "Faol so'rovlar mavjud emas",
        'current_tariff': "Joriy tarifingiz",
        'trial_until': "Sinov muddati tugash sanasi",
        'subscription_until': "Obuna tugash sanasi",
        'receipt': "Chek",
        'date': "Sana",
        'subtotal': "Summa",
        'discount': "Chegirma",
        'total': "Jami",
        'thank_you': "Xaridingiz uchun rahmat!",
        'return_policy': "10 kun ichida qaytarish mumkin",
        'bot_ready': "Bot ishga tayyor! Boshqarish uchun buyruqlardan foydalaning.",
        'tariff_selected': "Tanlangan tarif",
        'price': "Narx",
        'sum_month': "so'm/oy",
        'choose_option': "Variantni tanlang",
        'pay_now': "Hozir to'lash",
        'tariff_info_not_found': "Tarif ma'lumoti topilmadi",
        'status': "Holat",
        'active': "Faol",
        'inactive': "Nofaol",
        'available_features': "Mavjud funksiyalar",
        'activate_with_pay': "/pay bilan faollashtiring",
        'payment_history': "To'lovlar tarixi",
        'payment_history_empty': "To'lovlar tarixi bo'sh",
        'amount': "Miqdor",
        'sum': "so'm",
        'method': "Usul",
        'subscription_ends': "Obunangiz tugaydi",
        'ends_on': "Tugash sanasi",
        'renewal_price': "Yangilash narxi",
        'use_pay_to_renew': "Yangilash uchun /pay dan foydalaning",
        'error': "Xato",
        'product_id_error': "Mahsulot ID xatosi",
        'receipt_error': "Cheklarni olishda xato",
        'not_your_receipt': "Bu sizning chekingiz emas",
        'sold': "sotildi",
        'last_sold': "oxirgi sotilgan",
        'payment_processed': "To'lov qayta ishlandi",
        'workers_limit_reached': "❌ Tarifingiz uchun xodimlar chegarasiga yetildi. Maksimum: {limit}",
        'tariff_activated': "✅ '{tariff_name}' tarifi faollashtirildi!",
        'choose_payment_method': "💳 '{tariff_name}' tarifi uchun to'lov usulini tanlang:",
        'enter_number': "Iltimos, raqam kiriting",
        'subscription_active': "✅ Sizning obunangiz faol",
        'days_left': "Qolgan kunlar",
        'renew_now': "Hozir yangilash",
        'change_tariff': "Tarifni o'zgartirish",
        'renewal_success': "✅ Obuna muvaffaqiyatli yangilandi: {end_date}",
        'renewal_option': "🔄 Obunani yangilash",
        'new_search': "🔍 Yangi qidiruv",
        'want_new_search': "Yangi qidiruvni amalga oshirmoqchimisiz?",
        'help_barcode_bot': "🔍 *Shtrix-kod orqali qidiruv boti*\n\nBuyruqlar:\n/start - Ishni boshlash\n/search - Shtrix-kod orqali mahsulot qidirish\n/help - Yordam\n\nShunchaki mahsulot shtrix-kodini yuboring, va bot uni topadi.",
        'help_name_bot': "🔍 *Nom orqali qidiruv boti*\n\nBuyruqlar:\n/start - Ishni boshlash\n/search - Nom orqali mahsulot qidirish\n/help - Yordam\n\nShunchaki mahsulot nomini (yoki nomining bir qismini) yuboring, va bot barcha mos keladigan mahsulotlarni topadi.",
        'workers': "Xodimlar",
        'all_tariffs': "Barcha tariflar",
        'pay_subscription': "Obunani to'lash",
        'bot_registered': "✅ Bot muvaffaqiyatli ro'yxatdan o'tkazildi!",
        'bot_already_registered': "✅ Siz allaqachon ushbu botda ro'yxatdan o'tgansiz!",
        'bot_access_denied': "❌ Ushbu botga kirish huquqingiz yo'q",
        'main_bot_required': "❌ Avval asosiy botda ro'yxatdan o'ting /start",
        'auto_registration_success': "✅ Avtomatik ro'yxatdan o'tish bajarildi!",
        'bot_registration_prompt': "🤖 Ushbu botdan foydalanish uchun ro'yxatdan o'tish talab qilinadi. Ro'yxatdan o'tmoqchimisiz?",
        'register_now': "Hozir ro'yxatdan o'tish",
        'cancel_registration': "Ro'yxatdan o'tishni bekor qilish",
        'database_error': "❌ Ma'lumotlar bazasi xatosi. Keyinroq urinib ko'ring.",
        'network_error': "❌ Tarmoq xatosi. Ulanishni tekshiring.",
        'unknown_error': "❌ Noma'lum xato. Qo'llab-quvvatlash xizmatiga murojaat qiling.",
        'operation_cancelled': "❌ Operatsiya bekor qilindi",
        'try_again': "🔄 Qayta urinib ko'ring",
        'contact_admin': "👨‍💼 Administrator bilan bog'laning",
        'feature_coming_soon': "🚀 Funksiya tez orada mavjud bo'ladi",
        'maintenance': "🔧 Texnik ishlar olib borilmoqda",
        'server_overload': "⚠️ Server ortiqcha yuklangan. Keyinroq urinib ko'ring.",
        'invalid_input': "❌ Noto'g'ri kiritish. Qayta urinib ko'ring.",
        'timeout_error': "⏰ Kutish vaqti tugadi",
        'file_too_large': "📁 Fayl juda katta",
        'invalid_file_format': "❌ Noto'g'ri fayl formati",
        'operation_success': "✅ Operatsiya muvaffaqiyatli bajarildi",
        'processing': "⏳ Qayta islanmoqda...",
        'confirm_action': "❓ Harakatni tasdiqlang",
        'yes': "Ha",
        'no': "Yo'q",
        'back': "Orqaga",
        'next': "Keyingi",
        'finish': "Tugatish",
        'settings': "Sozlamalar",
        'profile': "Profil",
        'help': "Yordam",
        'support': "Qo'llab-quvvatlash",
        'about': "Dastur haqida",
        'version': "Versiya",
        'update': "Yangilash",
        'refresh': "Yangilash",
        'delete': "O'chirish",
        'edit': "Tahrirlash",
        'save': "Saqlash",
        'load_more': "Ko'proq yuklash",
        'view_all': "Hammasini ko'rish",
        'details': "Tafsilotlar",
        'summary': "Xulosa",
        'statistics': "Statistika",
        'reports': "Hisobotlar",
        'export': "Eksport",
        'import': "Import",
        'backup': "Zaxira nusxasi",
        'restore': "Qayta tiklash",
        'notifications': "Bildirishnomalar",
        'security': "Xavfsizlik",
        'privacy': "Maxfiylik",
        'terms': "Shartlar",
        'logout': "Chiqish"
    }
}


TEXTS_MENU = {
    'ru': {
        'menu_main_title': "📋 Главное меню",
        'settings_title': "⚙️ Настройки",
        'btn_start_sell': "🛒 Начать продажу",
        'btn_add_product': "➕ Добавить товар",
        'btn_set_discount': "💸 Скидка",
        'btn_search_name': "🔍 Поиск по имени",
        'btn_search_barcode': "🏷 Поиск по штрих-коду",
        'btn_receipts': "🧾 Чеки (10 дней)",
        'btn_settings': "⚙️ Настройки",
        'btn_pay_tariff': "💳 Оплатить тариф",
        'btn_change_tariff': "📦 Сменить тариф",
        'btn_my_tariff': "💼 Мой тариф",
        'btn_change_logo': "🖼 Изменить логотип",
        'btn_change_lang': "🌐 Изменить язык",
        'btn_payment_history': "📜 История платежей",
        'btn_back': "⬅️ Назад",
        'btn_logout': "🚪 Выйти из системы"
    },
    'uz': {
        'menu_main_title': "📋 Asosiy menyu",
        'settings_title': "⚙️ Sozlamalar",
        'btn_start_sell': "🛒 Savdoni boshlash",
        'btn_add_product': "➕ Mahsulot qo‘shish",
        'btn_set_discount': "💸 Chegirma",
        'btn_search_name': "🔍 Nomi bo‘yicha qidirish",
        'btn_search_barcode': "🏷 Shtrix-kod orqali qidirish",
        'btn_receipts': "🧾 10 kunlik cheklar",
        'btn_settings': "⚙️ Sozlamalar",
        'btn_pay_tariff': "💳 Tarif to‘lash",
        'btn_change_tariff': "📦 Tarifni o‘zgartirish",
        'btn_my_tariff': "💼 Mening tarifim",
        'btn_change_logo': "🖼 Logotipni o‘zgartirish",
        'btn_change_lang': "🌐 Tilni o‘zgartirish",
        'btn_payment_history': "📜 To‘lovlar tarixi",
        'btn_back': "⬅️ Ortga",
        'btn_logout': "🚪 Sistemadan chiqish"

    }
}


# === УТИЛИТЫ ===
def main_menu_markup(lang='ru'):
    t = TEXTS_MENU[lang]
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        t['btn_start_sell'],
        t['btn_add_product'],
        t['btn_set_discount'],
        t['btn_search_name'],
        t['btn_search_barcode'],
        t['btn_receipts'],
        t['btn_settings']
    )
    return markup


def settings_menu_markup(lang='ru'):
    t = TEXTS_MENU[lang]
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        t['btn_pay_tariff'],
        t['btn_change_tariff'],
        t['btn_my_tariff'],
        t['btn_change_logo'],
        t['btn_change_lang'],
        t['btn_payment_history'],
        t['btn_logout'],
        t['btn_back']
    )
    return markup

def is_company_name_unique(company_name):
    """Проверить уникальность имени компании"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE company_name = ?", (company_name,))
            return cursor.fetchone() is None
    except Exception as e:
        logger.error(f"Ошибка проверки уникальности компании: {e}")
        return False

def save_logo(user_id, image_data):
    """Сохранить логотип в базе данных"""
    try:
        # Конвертируем изображение в base64
        if isinstance(image_data, bytes):
            logo_base64 = base64.b64encode(image_data).decode('utf-8')
        else:
            # Если это file_id, получаем файл от Telegram
            file_info = bot.get_file(image_data)
            downloaded_file = bot.download_file(file_info.file_path)
            logo_base64 = base64.b64encode(downloaded_file).decode('utf-8')
        
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET logo_data = ? WHERE ID_of_user = ?", 
                          (logo_base64, str(user_id)))
            conn.commit()
        return True
    except Exception as e:
        logger.error(f"Ошибка сохранения логотипа: {e}")
        return False

def get_logo(user_id):
    """Получить логотип из базы данных"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT logo_data FROM users WHERE ID_of_user = ?", (str(user_id),))
            result = cursor.fetchone()
            
            if result and result[0]:
                return base64.b64decode(result[0])
        return None
    except Exception as e:
        logger.error(f"Ошибка получения логотипа: {e}")
        return None

def save_logo_to_file(user_id):
    """Сохранить логотип в файл для использования в чеках"""
    try:
        logo_data = get_logo(user_id)
        if logo_data:
            logo_path = os.path.join(ASSETS_DIR, f"logo_{user_id}.jpg")
            with open(logo_path, 'wb') as f:
                f.write(logo_data)
            return logo_path
    except Exception as e:
        logger.error(f"Ошибка сохранения логотипа в файл: {e}")
    return None

def get_company_db_name(company_name):
    """Получить имя БД для компании"""
    try:
        safe_name = re.sub(r'[^a-zA-Z0-9_]', '_', company_name)
        safe_name = safe_name.strip('_')
        if not safe_name:
            safe_name = 'default_company'
        return os.path.join(DATA_DIR, f"company_{safe_name.lower()}.sqlite")
    except Exception as e:
        logger.error(f"Ошибка получения имени БД компании: {e}")
        return os.path.join(DATA_DIR, "company_default.sqlite")

def get_user_company(user_id):
    """Получить компанию пользователя"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT company_name FROM users WHERE ID_of_user = ?", (str(user_id),))
            result = cursor.fetchone()
            return result[0] if result else None
    except Exception as e:
        logger.error(f"Ошибка получения компании пользователя: {e}")
        return None

def get_user_role(user_id):
    """Получить роль пользователя"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT role_of_user FROM users WHERE ID_of_user = ?", (str(user_id),))
            result = cursor.fetchone()
            return result[0] if result else None
    except Exception as e:
        logger.error(f"Ошибка получения роли пользователя: {e}")
        return None


def is_user_registered(user_id):
    """Проверить зарегистрирован ли пользователь (только наличие записи)"""
    try:
        uid = str(user_id)
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1 FROM users WHERE ID_of_user = ?", (uid,))
            return cursor.fetchone() is not None
    except Exception as e:
        logger.error(f"Ошибка проверки регистрации пользователя: {e}")
        return False

def is_user_active(user_id):
    """Проверить активен ли пользователь"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT is_active FROM users WHERE ID_of_user = ?", (str(user_id),))
            result = cursor.fetchone()
            return result[0] if result else False
    except Exception as e:
        logger.error(f"Ошибка проверки активности пользователя: {e}")
        return False

def get_user_language(user_id):
    """Получить язык пользователя"""
    try:
        # Сначала проверяем временное хранилище
        if user_id in user_languages:
            return user_languages[user_id]
        
        # Затем проверяем базу данных
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT language FROM user_settings WHERE user_id = ?", (user_id,))
            result = cursor.fetchone()
            if result:
                return result[0]
    except Exception as e:
        logger.error(f"Ошибка получения языка из БД: {e}")
    
    # По умолчанию русский
    return 'ru'

def set_user_language(user_id, language):
    """Установить язык пользователя"""
    try:
        user_languages[user_id] = language
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR REPLACE INTO user_settings (user_id, language) VALUES (?, ?)",
                (user_id, language)
            )
            conn.commit()
    except Exception as e:
        logger.error(f"Ошибка сохранения языка в БД: {e}")

def t(user_id, key, **kwargs):
    """Получить переведенный текст"""
    try:
        lang = get_user_language(user_id)
        text = TEXTS[lang].get(key, TEXTS['ru'].get(key, key))
        return text.format(**kwargs) if kwargs else text
    except Exception as e:
        logger.error(f"Ошибка перевода текста: {e}")
        return key  # Возвращаем ключ в случае ошибки

def is_allowed(user_id):
    """Проверить разрешен ли доступ пользователю"""
    return is_user_registered(user_id) and is_user_active(user_id)

def code_required(bot_instance):
    def decorator(func):
        def wrapper(message, *args, **kwargs):
            user_id = str(message.from_user.id)
            try:
                if not is_user_registered(user_id):
                    bot_instance.send_message(
                        message.chat.id,
                        "❌ Сначала зарегистрируйтесь через /start"
                    )
                    return
                if not is_user_active(user_id):
                    bot_instance.send_message(
                        message.chat.id,
                        "⚠️ Ваш аккаунт не активирован.\n"
                        "Выберите и оплатите тариф, чтобы начать работу."
                    )
                    return
                return func(message, *args, **kwargs)
            except Exception as e:
                print(f"[code_required] Ошибка: {e}")
                bot_instance.send_message(
                    message.chat.id,
                    f"⚠️ Ошибка проверки: {type(e).__name__}"
                )
        return wrapper
    return decorator

def registered_only(bot_instance):
    """Разрешает выполнение команды только зарегистрированным пользователям,
    независимо от активности тарифа."""
    def decorator(func):
        def wrapper(message, *args, **kwargs):
            user_id = str(message.from_user.id)
            try:
                if not is_user_registered(user_id):
                    bot_instance.send_message(
                        message.chat.id,
                        "❌ Сначала зарегистрируйтесь через /start"
                    )
                    return
                # активность не проверяем специально
                return func(message, *args, **kwargs)
            except Exception as e:
                logger.error(f"[registered_only] Ошибка: {e}")
                bot_instance.send_message(
                    message.chat.id,
                    "⚠️ Ошибка проверки регистрации."
                )
        return wrapper
    return decorator


def ensure_user_tables():
    """Создать таблицу пользователей с тарифами"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cur = conn.cursor()

            # Таблица пользователей
            cur.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ID_of_user TEXT UNIQUE,
                    company_name TEXT,
                    role_of_user TEXT,
                    password TEXT,
                    tariff TEXT DEFAULT 'business_lite',
                    subscription_end_date TEXT,
                    is_active BOOLEAN DEFAULT FALSE,
                    logo_data TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    main_bot_registered BOOLEAN DEFAULT FALSE,
                    add_bot_registered BOOLEAN DEFAULT FALSE,
                    sell_bot_registered BOOLEAN DEFAULT FALSE,
                    search_barcode_bot_registered BOOLEAN DEFAULT FALSE,
                    search_name_bot_registered BOOLEAN DEFAULT FALSE,
                    promo_used BOOLEAN DEFAULT FALSE
                )
            ''')

            
            # Таблица платежей
            cur.execute('''
                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT,
                    company_name TEXT,
                    amount REAL,
                    tariff TEXT,
                    payment_date TEXT,
                    period_start TEXT,
                    period_end TEXT,
                    status TEXT DEFAULT 'pending',
                    payment_method TEXT,
                    transaction_id TEXT,
                    FOREIGN KEY (user_id) REFERENCES users (ID_of_user)
                )
            ''')
            
            # Таблица настроек пользователя
            cur.execute('''
                CREATE TABLE IF NOT EXISTS user_settings (
                    user_id TEXT PRIMARY KEY,
                    language TEXT DEFAULT 'ru',
                    FOREIGN KEY (user_id) REFERENCES users (ID_of_user)
                )
            ''')
            
            conn.commit()
    except Exception as e:
        logger.error(f"Ошибка создания таблиц пользователей: {e}")

def ensure_company_tables(company_name):
    """Создать таблицы для компании"""
    try:
        db_name = get_company_db_name(company_name)
        with sqlite3.connect(db_name) as conn:
            cur = conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, 
                    product_id VARCHAR(100) UNIQUE, 
                    name VARCHAR(100), 
                    quantity INTEGER, 
                    price INTEGER
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS receipts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT,
                    total INTEGER,
                    discount TEXT,
                    items TEXT
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS discounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id TEXT UNIQUE,
                    discount INTEGER
                )
            """)
            conn.commit()
    except Exception as e:
        logger.error(f"Ошибка создания таблиц компании: {e}")

def get_company_connection(user_id):
    """Получить соединение с БД компании пользователя"""
    try:
        company = get_user_company(user_id)
        if not company:
            return None
        db_name = get_company_db_name(company)
        return sqlite3.connect(db_name)
    except Exception as e:
        logger.error(f"Ошибка получения соединения с БД компании: {e}")
        return None

def parse_discount_text(text):
    """Парсинг текста скидки"""
    try:
        if not text:
            return None
        t = text.strip()
        if t.endswith('%'):
            try:
                num = t.rstrip('%').strip().replace(',', '.')
                val = float(num)
                return ('percent', val)
            except:
                return None
        num = re.sub(r'[^\d\.,-]', '', t)
        if not num:
            return None
        num = num.replace(',', '')
        try:
            val = int(float(num))
            return ('amount', val)
        except:
            return None
    except Exception as e:
        logger.error(f"Ошибка парсинга скидки: {e}")
        return None

def calc_totals_for_receipt(receipt_list, discount_meta=None):
    """Расчет итогов для чека с учетом количества товаров - ИСПРАВЛЕННАЯ ВЕРСИЯ"""
    try:
        subtotal = 0
        for item in receipt_list:
            # Берем цену за единицу и умножаем на количество
            quantity = item.get('quantity', 1)
            price_per_unit = item['final_price']  # Это цена за единицу со скидкой
            subtotal += price_per_unit * quantity
        
        discount_value = 0
        if discount_meta:
            typ, val = discount_meta
            if typ == 'percent':
                discount_value = int(subtotal * (val / 100.0))
            elif typ == 'amount':
                discount_value = int(val)
            discount_value = max(0, min(discount_value, subtotal))
        
        total_after = subtotal - discount_value
        return subtotal, discount_value, total_after
    except Exception as e:
        logger.error(f"Ошибка расчета итогов чека: {e}")
        return 0, 0, 0

def get_discounted_price(user_id, product_id, base_price):
    """Получить цену со скидкой для товара"""
    try:
        company = get_user_company(user_id)
        if not company:
            return base_price, None
            
        db_name = get_company_db_name(company)
        with sqlite3.connect(db_name) as conn:
            cur = conn.cursor()
            cur.execute("SELECT discount FROM discounts WHERE product_id=?", (product_id,))
            row = cur.fetchone()
        if row:
            d = row[0]
            final = int(base_price * (100 - d) / 100)
            return final, d
        return base_price, None
    except Exception as e:
        logger.error(f"Ошибка получения цены со скидкой: {e}")
        return base_price, None

def check_tariff_access(user_id, required_feature):
    """Проверить доступ к функции по тарифу"""
    try:
        if not is_user_active(user_id):
            return False
            
        company = get_user_company(user_id)
        if not company:
            return False
        
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT tariff, subscription_end_date FROM users WHERE ID_of_user = ?", (str(user_id),))
            result = cursor.fetchone()
        
        if not result:
            return False
        
        tariff_id, sub_end = result
        
        # Проверяем активна ли подписка
        current_time = datetime.now()
        
        if sub_end:
            try:
                sub_date = datetime.strptime(sub_end, "%Y-%m-%d")
                if current_time > sub_date:
                    return False
            except:
                return False
        
        tariff = TARIFFS.get(tariff_id, {})
        
        # Базовые функции доступны во всех тарифах
        basic_features = ['add_product', 'sell_product', 'view_receipts', 'basic_operations']
        
        if required_feature in basic_features:
            return True
        
        # Проверяем доступ к специальным функции
        if required_feature == 'add_bot' and 'add' in tariff.get('bots_config', []):
            return True
        elif required_feature == 'sell_bot' and 'sell' in tariff.get('bots_config', []):
            return True
        elif required_feature == 'search_barcode' and 'search_barcode' in tariff.get('bots_config', []):
            return True
        elif required_feature == 'search_name' and 'search_name' in tariff.get('bots_config', []):
            return True
        elif required_feature == 'website' and tariff.get('website', False):
            return True
        elif required_feature == 'admin_bot':  # Функция скидок доступна в премиум тарифах
            return tariff_id in ['business_pro', 'business_premium']
        
        return False
    except Exception as e:
        logger.error(f"Ошибка проверки доступа к тарифу: {e}")
        return False

def tariff_required(feature):
    """Декоратор для проверки доступа по тарифу"""
    def decorator(func):
        def wrapper(message, *args, **kwargs):
            try:
                user_id = message.from_user.id
                if not check_tariff_access(user_id, feature):
                    try:
                        if hasattr(message, 'reply_text'):
                            message.reply_text(t(user_id, 'tariff_not_available'))
                        else:
                            bot.send_message(message.chat.id, t(user_id, 'tariff_not_available'))
                    except Exception as e:
                        logger.error(f"Ошибка отправки сообщения: {e}")
                    return
                return func(message, *args, **kwargs)
            except Exception as e:
                logger.error(f"Ошибка в декораторе tariff_required: {e}")
                try:
                    bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
                except:
                    pass
        return wrapper
    return decorator

def activate_tariff_features(user_id, tariff_id):
    """Активировать функции тарифа"""
    try:
        tariff = TARIFFS[tariff_id]
        company = get_user_company(user_id)
        
        if not company:
            return
        
        # Создаем/обновляем БД компании
        ensure_company_tables(company)
        
        logger.info(f"Активирован тариф {tariff_id} для пользователя {user_id}, компания {company}")
    except Exception as e:
        logger.error(f"Ошибка активации тарифа: {e}")

def basic_feature_required(bot_instance):
    """Проверка наличия активного тарифа (базовая версия)"""
    def decorator(func):
        def wrapper(message, *args, **kwargs):
            user_id = str(message.from_user.id)
            try:
                # Проверяем, зарегистрирован ли пользователь
                if not is_user_registered(user_id):
                    bot_instance.send_message(
                        message.chat.id,
                        "❌ Сначала зарегистрируйтесь через /start"
                    )
                    return

                # Проверяем, активен ли тариф
                if not is_user_active(user_id):
                    bot_instance.send_message(
                        message.chat.id,
                        "🔒 Эта функция доступна только после активации тарифа."
                    )
                    return

                # Всё нормально — выполняем команду
                return func(message, *args, **kwargs)

            except Exception as e:
                print(f"[basic_feature_required] Ошибка: {e}")
                bot_instance.send_message(
                    message.chat.id,
                    "⚠️ Внутренняя ошибка при проверке тарифа."
                )
        return wrapper
    return decorator

def can_add_worker(owner_id):
    """Проверить можно ли добавить еще работника"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            # Получаем тариф владельца
            cursor.execute("SELECT tariff FROM users WHERE ID_of_user = ?", (str(owner_id),))
            result = cursor.fetchone()
            
            if not result:
                return False
                
            tariff_id = result[0]
            tariff = TARIFFS.get(tariff_id, {})
            workers_limit = tariff.get('workers_limit', 0)
            
            # Считаем текущее количество работников
            cursor.execute("SELECT COUNT(*) FROM users WHERE company_name = (SELECT company_name FROM users WHERE ID_of_user = ?) AND role_of_user = 'worker'", (str(owner_id),))
            current_workers = cursor.fetchone()[0]
            
            return current_workers < workers_limit
    except Exception as e:
        logger.error(f"Ошибка проверки возможности добавления работника: {e}")
        return False

def get_workers_limit(owner_id):
    """Получить лимит работников для тарифа"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT tariff FROM users WHERE ID_of_user = ?", (str(owner_id),))
            result = cursor.fetchone()
            
            if not result:
                return 0
                
            tariff_id = result[0]
            tariff = TARIFFS.get(tariff_id, {})
            return tariff.get('workers_limit', 0)
    except Exception as e:
        logger.error(f"Ошибка получения лимита работников: {e}")
        return 0

def get_current_workers_count(owner_id):
    """Получить текущее количество работников"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM users WHERE company_name = (SELECT company_name FROM users WHERE ID_of_user = ?) AND role_of_user = 'worker'", (str(owner_id),))
            return cursor.fetchone()[0]
    except Exception as e:
        logger.error(f"Ошибка получения количества работников: {e}")
        return 0

def is_user_registered_in_bot(user_id, bot_type):
    """Проверить зарегистрирован ли пользователь в конкретном боте"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute(f"SELECT {bot_type}_registered FROM users WHERE ID_of_user = ?", (str(user_id),))
            result = cursor.fetchone()
            return result[0] if result else False
    except Exception as e:
        logger.error(f"Ошибка проверки регистрации в боте: {e}")
        return False

def register_user_in_bot(user_id, bot_type):
    """Зарегистрировать пользователя в конкретном боте"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute(f"UPDATE users SET {bot_type}_registered = TRUE WHERE ID_of_user = ?", (str(user_id),))
            conn.commit()
    except Exception as e:
        logger.error(f"Ошибка регистрации пользователя в боте: {e}")

def get_bot_type(bot_instance):
    """Получить тип бота по экземпляру"""
    try:
        if bot_instance == bot:
            return 'main_bot'
        elif bot_instance == botadd:
            return 'add_bot'
        elif bot_instance == botsell:
            return 'sell_bot'
        elif bot_instance == botswb:
            return 'search_barcode_bot'
        elif bot_instance == botswn:
            return 'search_name_bot'
        return None
    except Exception as e:
        logger.error(f"Ошибка определения типа бота: {e}")
        return None

def auto_register_in_other_bots(user_id):
    """Автоматическая регистрация во всех ботах при регистрации в основном"""
    try:
        if is_user_registered_in_bot(user_id, 'main_bot'):
            # Автоматически регистрируем во всех доступных ботах
            register_user_in_bot(user_id, 'add_bot')
            register_user_in_bot(user_id, 'sell_bot')
            register_user_in_bot(user_id, 'search_barcode_bot')
            register_user_in_bot(user_id, 'search_name_bot')
            return True
        return False
    except Exception as e:
        logger.error(f"Ошибка автоматической регистрации в ботах: {e}")
        return False

def delete_message_after_callback(bot_instance, call):
    """Удалить сообщение после нажатия инлайн кнопки"""
    try:
        bot_instance.delete_message(call.message.chat.id, call.message.message_id)
    except Exception as e:
        logger.error(f"Ошибка удаления сообщения: {e}")


@bot.message_handler(commands=['logout'])
def handle_logout(message):
    """Удаление компании (для владельца) или аккаунта (для работника)"""
    try:
        user_id = str(message.from_user.id)

        if not is_user_registered(user_id):
            bot.send_message(message.chat.id, t(user_id, 'not_registered'))
            return

        role = get_user_role(user_id)
        company = get_user_company(user_id)

        if not company:
            bot.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return

        markup = InlineKeyboardMarkup()
        markup.add(
            InlineKeyboardButton(t(user_id, 'yes'), callback_data=f"logout_confirm_{user_id}"),
            InlineKeyboardButton(t(user_id, 'no'), callback_data=f"logout_cancel_{user_id}")
        )

        if role == 'owner':
            text = f"⚠️ {t(user_id, 'confirm_action')}\n\nУдалить компанию '{company}' и всех работников?"
        else:
            text = f"⚠️ {t(user_id, 'confirm_action')}\n\nУдалить ваш аккаунт из компании '{company}'?"

        bot.send_message(message.chat.id, text, reply_markup=markup)

    except Exception as e:
        logger.error(f"Ошибка при вызове /logout: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))


@bot.callback_query_handler(func=lambda call: call.data.startswith('logout_'))
def handle_logout_callback(call):
    try:
        user_id = str(call.from_user.id)
        data = call.data

        if data.startswith('logout_cancel_'):
            bot.answer_callback_query(call.id, "❌ Отменено")
            bot.delete_message(call.message.chat.id, call.message.message_id)
            return

        if data.startswith('logout_confirm_'):
            role = get_user_role(user_id)
            company = get_user_company(user_id)

            with sqlite3.connect(USER_DB) as conn:
                cursor = conn.cursor()

                if role == 'owner':
                    # Удаляем всех пользователей компании
                    cursor.execute("DELETE FROM users WHERE company_name = ?", (company,))
                    conn.commit()

                    # Удаляем базу данных компании
                    db_path = get_company_db_name(company)
                    if os.path.exists(db_path):
                        os.remove(db_path)

                    bot.send_message(call.message.chat.id, f"✅ Компания '{company}' и все её данные удалены.")

                else:
                    # Удаляем только аккаунт работника
                    cursor.execute("DELETE FROM users WHERE ID_of_user = ?", (user_id,))
                    conn.commit()
                    bot.send_message(call.message.chat.id, "✅ Ваш аккаунт успешно удалён из компании.")

            bot.delete_message(call.message.chat.id, call.message.message_id)
            bot.answer_callback_query(call.id)

    except Exception as e:
        logger.error(f"Ошибка при удалении компании/аккаунта: {e}")
        try:
            bot.send_message(call.message.chat.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

@bot.message_handler(commands=['promo'])
def handle_promo_start(message):
    try:
        user_id = str(message.from_user.id)

        if not is_user_registered(user_id):
            bot.send_message(message.chat.id, t(user_id, 'not_registered'))
            return

        bot.send_message(message.chat.id, "🎁 Введите промокод:")
        bot.register_next_step_handler(message, handle_promocode_entry)

    except Exception as e:
        logger.error(f"Ошибка при запуске промокода: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))


def handle_promocode_entry(message):
    try:
        user_id = str(message.from_user.id)
        promo = message.text.strip().upper()

        # Проверяем промокод
        if promo not in ACTIVE_PROMOCODES or not ACTIVE_PROMOCODES[promo]['active']:
            bot.send_message(message.chat.id, "❌ Неверный или недействительный промокод.")
            return

        # Проверяем в базе, использовал ли уже
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT tariff, promo_used FROM users WHERE ID_of_user = ?", (user_id,))
            res = cursor.fetchone()
            if not res:
                bot.send_message(message.chat.id, t(user_id, 'not_registered'))
                return

            tariff, promo_used = res

        if promo_used:
            bot.send_message(message.chat.id, "⚠️ Вы уже использовали промокод ранее.")
            return

        if tariff == 'business_lite':
            bot.send_message(message.chat.id, "❌ Для тарифа *Business Lite* промокод недоступен.", parse_mode="Markdown")
            return

        # ✅ Отмечаем промокод как активированный, чтобы нельзя было снова ввести
        with sqlite3.connect(USER_DB) as conn:
            cur = conn.cursor()
            cur.execute("UPDATE users SET promo_used = TRUE WHERE ID_of_user = ?", (user_id,))
            conn.commit()

        # Сохраняем состояние
        user_promocode_states[user_id] = {
            "promo": promo,
            "tariff": tariff
        }

        # Просим контакт
        markup = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
        contact_btn = types.KeyboardButton("📞 Отправить контакт", request_contact=True)
        markup.add(contact_btn)
        bot.send_message(message.chat.id, "📞 Пожалуйста, отправьте ваш контакт для связи:", reply_markup=markup)

    except Exception as e:
        logger.error(f"Ошибка обработки промокода: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))


@bot.message_handler(content_types=['contact'])
def handle_contact(message):
    try:
        user_id = str(message.from_user.id)
        contact = message.contact.phone_number if message.contact else None
        state = user_promocode_states.get(user_id)

        if not state:
            return  # контакт не связан с промокодом

        state["contact"] = contact

        markup = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
        location_btn = types.KeyboardButton("📍 Отправить местоположение", request_location=True)
        markup.add(location_btn)
        bot.send_message(message.chat.id, "📍 Теперь отправьте локацию вашего магазина:", reply_markup=markup)

    except Exception as e:
        logger.error(f"Ошибка обработки контакта: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))


@bot.message_handler(content_types=['location'])
def handle_location(message):
    try:
        user_id = str(message.from_user.id)
        state = user_promocode_states.get(user_id)
        if not state:
            return

        tariff = state["tariff"]
        contact = state.get("contact")
        location = message.location

        # --- для бизнес тарифов ---
        if tariff in ['business_pro', 'business_premium']:
            bonus = "📦 Сканер штрих-кодов + Термопринтер чеков"
            bot.send_message(message.chat.id, f"✅ Спасибо! Вам будут предоставлены: {bonus}")
            send_owner_notification(contact, bonus, location)
            user_promocode_states.pop(user_id, None)
            return

        elif tariff in ['the_business', 'business_plus']:
            markup = InlineKeyboardMarkup()
            markup.add(
                InlineKeyboardButton("📷 Сканер штрих-кодов", callback_data=f"bonus_scanner_{user_id}"),
                InlineKeyboardButton("🖨️ Термопринтер чеков", callback_data=f"bonus_printer_{user_id}")
            )
            bot.send_message(message.chat.id, "🎁 Что вы желаете получить?", reply_markup=markup)
            state["location"] = location
            user_promocode_states[user_id] = state
            return

    except Exception as e:
        logger.error(f"Ошибка обработки местоположения: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))


@bot.callback_query_handler(func=lambda call: call.data.startswith("bonus_"))
def handle_bonus_choice(call):
    try:
        data = call.data.split("_")
        bonus_type = data[1]
        user_id = data[2]
        state = user_promocode_states.get(user_id)
        if not state:
            bot.answer_callback_query(call.id, "Сессия истекла.")
            return

        bonus_map = {
            "scanner": "📷 Сканер штрих-кодов",
            "printer": "🖨️ Термопринтер чеков"
        }
        bonus = bonus_map.get(bonus_type, "🎁 Неизвестный бонус")

        contact = state.get("contact")
        location = state.get("location")

        bot.send_message(call.message.chat.id, f"✅ Спасибо! Вам будет предоставлен: {bonus}")
        send_owner_notification(contact, bonus, location)

        user_promocode_states.pop(user_id, None)
        bot.delete_message(call.message.chat.id, call.message.message_id)
        bot.answer_callback_query(call.id)

    except Exception as e:
        logger.error(f"Ошибка выбора бонуса: {e}")
        bot.answer_callback_query(call.id, "Ошибка.")



def send_owner_notification(contact, bonus, location):
    try:
        text = f"📨 Новый промокод-запрос!\n\n📞 Пользователь: {contact}\n🎁 Желает получить: {bonus}\n\n📍 Ниже адрес магазина:"
        bot.send_message(OWNER_ID, text)

        if location:
            bot.send_location(OWNER_ID, latitude=location.latitude, longitude=location.longitude)

        # Помечаем промокод как использованный
        with sqlite3.connect(USER_DB) as conn:
            cur = conn.cursor()
            cur.execute("UPDATE users SET promo_used = TRUE WHERE ID_of_user = ?", (contact,))
            conn.commit()

    except Exception as e:
        logger.error(f"Ошибка отправки уведомления владельцу: {e}")


# === СИСТЕМА РЕГИСТРАЦИИ ===

def setup_registration_handlers(bot_instance):
    """Настройка обработчиков регистрации для бота (исправленная и стабильная версия).

    Функционал:
    - Поддержка выбора языка.
    - Регистрация владельца: создаёт компанию, БД компании и автоматически регистрирует в ботах.
    - Регистрация работника: работник вводит название компании и пароль; если пароль совпадает,
      отправляется запрос на подтверждение владельцу(ям). После подтверждения работник активируется.
    - Все вызовы t(...) используют только позиционный user_id (избегаем передачи user_id через kwargs).
    - Уведомления владельцу с Inline-кнопками "Разрешить" / "Отклонить".
    """
    bot_type = get_bot_type(bot_instance)

    @bot_instance.message_handler(commands=['start'])
    def start_handler(message):
        try:
            user_id = str(message.from_user.id)
            ensure_user_tables()

            current_bot_registered = is_user_registered_in_bot(user_id, bot_type) if bot_type else False
            main_bot_registered = is_user_registered_in_bot(user_id, 'main_bot')

            if current_bot_registered:
                bot_instance.send_message(message.chat.id, t(user_id, 'bot_already_registered'))
                return

            if main_bot_registered and bot_type != 'main_bot':
                register_user_in_bot(user_id, bot_type)
                bot_instance.send_message(message.chat.id, t(user_id, 'auto_registration_success'))
                return

            if bot_type != 'main_bot' and not main_bot_registered:
                markup = InlineKeyboardMarkup()
                markup.add(InlineKeyboardButton("✅ " + t(user_id, 'register_now'), callback_data=f"register_{bot_type}"))
                markup.add(InlineKeyboardButton("❌ " + t(user_id, 'cancel_registration'), callback_data="cancel_registration"))
                bot_instance.send_message(message.chat.id, t(user_id, 'bot_registration_prompt'), reply_markup=markup)
                return

            # Основной бот: проверяем, есть ли запись о пользователе
            with sqlite3.connect(USER_DB) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT ID_of_user, company_name, role_of_user, is_active FROM users WHERE ID_of_user = ?", (user_id,))
                user = cursor.fetchone()

            if user:
                bot_instance.send_message(message.chat.id, t(user_id, 'welcome_message'))
                if not is_user_active(user_id):
                    bot_instance.send_message(message.chat.id, t(user_id, 'subscription_expired'))
            else:
                # Начинаем регистрацию: выбор языка
                markup = ReplyKeyboardMarkup(resize_keyboard=True)
                markup.add(KeyboardButton("🇷🇺 Русский"), KeyboardButton("🇺🇿 O'zbek"))
                bot_instance.send_message(message.chat.id, t(user_id, 'choose_language'), reply_markup=markup)
        except Exception as e:
            logger.error(f"Ошибка в обработчике start: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
            except:
                pass

    @bot_instance.callback_query_handler(func=lambda call: call.data.startswith('register_'))
    def handle_bot_registration(call):
        try:
            user_id = str(call.from_user.id)
            bot_type_to_register = call.data.replace('register_', '')

            if not is_user_registered_in_bot(user_id, 'main_bot'):
                bot_instance.send_message(call.message.chat.id, t(user_id, 'main_bot_required'))
                delete_message_after_callback(bot_instance, call)
                bot_instance.answer_callback_query(call.id)
                return

            register_user_in_bot(user_id, bot_type_to_register)
            bot_instance.send_message(call.message.chat.id, t(user_id, 'bot_registered'))
            delete_message_after_callback(bot_instance, call)
            bot_instance.answer_callback_query(call.id)
        except Exception as e:
            logger.error(f"Ошибка в обработчике регистрации бота: {e}")
            try:
                bot_instance.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
            except:
                pass

    @bot_instance.callback_query_handler(func=lambda call: call.data == 'cancel_registration')
    def handle_cancel_registration(call):
        try:
            user_id = call.from_user.id
            bot_instance.send_message(call.message.chat.id, t(user_id, 'registration_cancelled'))
            delete_message_after_callback(bot_instance, call)
            bot_instance.answer_callback_query(call.id)
        except Exception as e:
            logger.error(f"Ошибка в обработчике отмены регистрации: {e}")
            try:
                bot_instance.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
            except:
                pass

    @bot_instance.message_handler(func=lambda message: message.text in ["🇷🇺 Русский", "🇺🇿 O'zbek"])
    def handle_language_selection(message):
        try:
            user_id = message.from_user.id
            if message.text == "🇷🇺 Русский":
                set_user_language(user_id, 'ru')
                bot_instance.send_message(message.chat.id, t(user_id, 'language_set', language="Русский"))
            else:
                set_user_language(user_id, 'uz')
                bot_instance.send_message(message.chat.id, t(user_id, 'language_set', language="O'zbek"))

            # создаём клавиатуру для выбора роли
            markup = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
            markup.add(
                KeyboardButton(t(user_id, 'role_owner')),
                KeyboardButton(t(user_id, 'role_worker'))
            )

            bot_instance.send_message(
                message.chat.id,
                t(user_id, 'choose_role'),
                reply_markup=markup
            )

            # ждем выбора роли
            bot_instance.register_next_step_handler(message, process_authorize)
        except Exception as e:
            logger.error(f"Ошибка в обработчике выбора языка: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
            except:
                pass


    def process_authorize(message):
        try:
            role = message.text.strip().lower()
            user_id = str(message.from_user.id)
            user_states[user_id] = {"role": role}

            # убираем клавиатуру после выбора
            bot_instance.send_message(message.chat.id, "✅", reply_markup=ReplyKeyboardRemove())

            # поддержка обоих языков
            if role in [t(user_id, 'role_owner').lower(), "владелец", "egasi", "owner"]:
                bot_instance.send_message(message.chat.id, t(user_id, 'enter_company_name'))
                bot_instance.register_next_step_handler(message, company_owner)

            elif role in [t(user_id, 'role_worker').lower(), "работник", "xodim", "worker"]:
                msg = bot_instance.send_message(message.chat.id, t(user_id, 'enter_company_name'))
                bot_instance.register_next_step_handler(msg, worker_enter_company)

            else:
                # если ввёл что-то не из кнопок — повторяем выбор
                markup = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
                markup.add(
                    KeyboardButton(t(user_id, 'role_owner')),
                    KeyboardButton(t(user_id, 'role_worker'))
                )
                bot_instance.send_message(message.chat.id, '⚠ ' + t(user_id, 'choose_role'), reply_markup=markup)
                bot_instance.register_next_step_handler(message, process_authorize)

        except Exception as e:
            logger.error(f"Ошибка в обработчике авторизации: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
            except:
                pass

    def company_owner(message):
        try:
            user_id = str(message.from_user.id)
            company_name = message.text.strip()

            # Проверяем уникальность имени компании
            with sqlite3.connect(USER_DB) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM users WHERE company_name = ?", (company_name,))
                existing_company = cursor.fetchone()

            if existing_company:
                bot_instance.send_message(message.chat.id, t(user_id, 'company_exists'))
                bot_instance.register_next_step_handler(message, company_owner)
                return

            user_states[user_id]["company"] = company_name
            bot_instance.send_message(message.chat.id, t(user_id, 'enter_password'))
            bot_instance.register_next_step_handler(message, enter_the_password_for_the_company)
        except Exception as e:
            logger.error(f"Ошибка в обработчике владельца компании: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
            except:
                pass

    def enter_the_password_for_the_company(message):
        try:
            user_id = str(message.from_user.id)
            company_password = message.text.strip()
            company_name = user_states.get(user_id, {}).get("company")
            if not company_name:
                bot_instance.send_message(message.chat.id, t(user_id, 'invalid_input'))
                return

            # Сохраняем владельца в users и создаём БД компании
            ensure_company_tables(company_name)
            with sqlite3.connect(USER_DB) as conn:
                cur = conn.cursor()
                cur.execute("INSERT INTO users (ID_of_user, company_name, role_of_user, password, main_bot_registered, is_active) VALUES (?, ?, ?, ?, ?, ?)",
                            (user_id, company_name, 'owner', company_password, True, True))
                conn.commit()

            auto_register_in_other_bots(user_id)
            bot_instance.send_message(message.chat.id, t(user_id, 'registration_complete'))
            choose_tariff_for_owner(message, user_id)
            user_states.pop(user_id, None)
        except Exception as e:
            logger.error(f"Ошибка в обработчике пароля компании: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
            except:
                pass
        finally:
            user_states.pop(str(message.from_user.id), None)

    def choose_tariff_for_owner(message, user_id):
        try:
            markup = InlineKeyboardMarkup(row_width=2)
            for tariff_id, tariff_info in TARIFFS.items():
                price_text = f"{tariff_info['price']:,} сум/мес"
                button_text = f"{tariff_info['name']} - {price_text}"
                markup.add(InlineKeyboardButton(button_text, callback_data=f"tariff_{tariff_id}"))
            bot_instance.send_message(message.chat.id, t(user_id, 'choose_tariff'), reply_markup=markup)
        except Exception as e:
            logger.error(f"Ошибка выбора тарифа: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(user_id, 'unknown_error'))
            except:
                pass

    # -------------------- Регистрация работника --------------------


    def worker_enter_company(message):
        """Работник вводит название компании; затем просим пароль компании"""
        try:
            user_id = str(message.from_user.id)
            company_name = message.text.strip()
            user_states[user_id] = {'company': company_name}
            bot_instance.send_message(message.chat.id, t(user_id, 'enter_password'))
            bot_instance.register_next_step_handler(message, worker_enter_password)
        except Exception as e:
            logger.error(f"Ошибка worker_enter_company: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
            except:
                pass

    def worker_enter_password(message):
        """Работник вводит пароль компании — если совпадает, отправляем запрос владельцу на подтверждение"""
        try:
            user_id = str(message.from_user.id)
            entered = message.text.strip()
            company_name = user_states.get(user_id, {}).get('company')
            if not company_name:
                bot_instance.send_message(message.chat.id, t(user_id, 'invalid_input'))
                return

            # Проверяем пароль владельца для этой компании (ищем любого owner)
            with sqlite3.connect(USER_DB) as conn:
                cur = conn.cursor()
                cur.execute("SELECT ID_of_user, password FROM users WHERE company_name = ? AND role_of_user = 'owner'", (company_name,))
                owners = cur.fetchall()

            if not owners:
                bot_instance.send_message(message.chat.id, t(user_id, 'company_not_found'))
                return

            # Если пароль совпадает с паролем какого-то владельца — отправляем запрос на подтверждение
            matched_owner_ids = [row[0] for row in owners if str(row[1]) == entered]
            if matched_owner_ids:
                # Создаём временную заявку на присоединение
                pending_requests[user_id] = {'company': company_name, 'requested_at': datetime.now().isoformat()}

                # Отправляем уведомление всем владельцам компании
                for owner_row in owners:
                    owner_id = str(owner_row[0])
                    try:
                        markup = InlineKeyboardMarkup(row_width=2)
                        markup.add(InlineKeyboardButton(t(owner_id, 'yes'), callback_data=f"approve_worker_{user_id}"))
                        markup.add(InlineKeyboardButton(t(owner_id, 'no'), callback_data=f"deny_worker_{user_id}"))

                        owner_chat = int(owner_id)
                        bot_instance.send_message(
                            owner_chat,
                            t(owner_id, 'owner_approval_request').format(user_id=user_id),
                            reply_markup=markup
                        )
                    except Exception as e:
                        logger.error(f"Не удалось отправить запрос владельцу {owner_id}: {e}")

                bot_instance.send_message(message.chat.id, t(user_id, 'worker_waiting_approval'))
            else:
                bot_instance.send_message(message.chat.id, t(user_id, 'invalid_password'))
        except Exception as e:
            logger.error(f"Ошибка worker_enter_password: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
            except:
                pass
        finally:
            user_states.pop(str(message.from_user.id), None)

    @bot_instance.callback_query_handler(func=lambda call: call.data.startswith('approve_worker_') or call.data.startswith('deny_worker_'))
    def handle_owner_approval(call):
        """Обработчик подтверждения владельцем присоединения работника"""
        try:
            data = call.data
            approver_id = str(call.from_user.id)

            if data.startswith('approve_worker_'):
                worker_id = data.replace('approve_worker_', '')
                action = 'approve'
            else:
                worker_id = data.replace('deny_worker_', '')
                action = 'deny'

            # Проверяем, принадлежит ли апрувер той же компании (owner)
            with sqlite3.connect(USER_DB) as conn:
                cur = conn.cursor()
                cur.execute("SELECT company_name, role_of_user FROM users WHERE ID_of_user = ?", (approver_id,))
                approver_row = cur.fetchone()

            if not approver_row or approver_row[1] != 'owner':
                bot_instance.answer_callback_query(call.id, t(approver_id, 'access_denied'))
                delete_message_after_callback(bot_instance, call)
                return

            approver_company = approver_row[0]
            pending = pending_requests.get(worker_id)
            if not pending or pending.get('company') != approver_company:
                bot_instance.answer_callback_query(call.id, t(approver_id, 'no_pending_requests'))
                delete_message_after_callback(bot_instance, call)
                return

            if action == 'approve':
                # Проверяем лимит работников
                if not can_add_worker(approver_id):
                    limit = get_workers_limit(approver_id)
                    bot_instance.send_message(call.message.chat.id, t(approver_id, 'workers_limit_reached', limit=limit))
                    bot_instance.answer_callback_query(call.id)
                    delete_message_after_callback(bot_instance, call)
                    return
                # Активируем работника в таблице users (создаём запись, если её нет)
                with sqlite3.connect(USER_DB) as conn:
                    cur = conn.cursor()
                    cur.execute("SELECT 1 FROM users WHERE ID_of_user = ?", (worker_id,))
                    exists = cur.fetchone()
                    if exists:
                        cur.execute("UPDATE users SET company_name = ?, role_of_user = ?, is_active = TRUE WHERE ID_of_user = ?", (approver_company, 'worker', worker_id))
                    else:
                        cur.execute("INSERT INTO users (ID_of_user, company_name, role_of_user, password, is_active) VALUES (?, ?, ?, ?, ?)", (worker_id, approver_company, 'worker', '', True))
                    conn.commit()

                try:
                    bot_instance.send_message(int(worker_id), t(worker_id, 'access_granted'))
                except Exception as e:
                    logger.error(f"Не удалось уведомить работника {worker_id}: {e}")

                bot_instance.send_message(int(approver_id), t(approver_id, 'access_granted'))
            else:
                # Отклонено владельцем
                try:
                    bot_instance.send_message(int(worker_id), t(worker_id, 'access_denied_owner'))
                except Exception as e:
                    logger.error(f"Не удалось уведомить работника {worker_id}: {e}")
                bot_instance.send_message(int(approver_id), t(approver_id, 'access_denied_owner'))

            # Удаляем заявку
            pending_requests.pop(worker_id, None)
            delete_message_after_callback(bot_instance, call)
            bot_instance.answer_callback_query(call.id)
        except Exception as e:
            logger.error(f"Ошибка в обработчике подтверждения работника: {e}")
            try:
                bot_instance.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
            except:
                pass


    @bot_instance.callback_query_handler(func=lambda call: call.data.startswith('method_'))
    def process_payment_method(call):
        try:
            user_id = call.from_user.id
            data = call.data.split('_', 2)

            if data[1] == 'cancel':
                bot_instance.send_message(call.message.chat.id, t(user_id, 'payment_canceled'))
                delete_message_after_callback(bot_instance, call)
                bot_instance.answer_callback_query(call.id)
                return

            method = data[1]
            tariff_id = data[2] if len(data) > 2 else None

            if not tariff_id:
                tariff_id = payment_sessions.get(user_id, {}).get('tariff')

            if not tariff_id:
                bot_instance.answer_callback_query(call.id, "❌ Сессия платежа не найдена")
                return

            payment_sessions.setdefault(user_id, {})['method'] = method

            bot_instance.send_message(call.message.chat.id, t(user_id, 'payment_processing'))
            time.sleep(1)

            process_payment_success(user_id, tariff_id, method)

            delete_message_after_callback(bot_instance, call)
            bot_instance.answer_callback_query(call.id, t(user_id, 'payment_processed'))
        except Exception as e:
            logger.error(f"Ошибка в обработчике метода платежа: {e}")
            bot_instance.answer_callback_query(call.id, t(user_id, 'unknown_error'))


    def process_payment_success(user_id, tariff_id, method):
        """Обработка успешного платежа"""
        try:
            tariff = TARIFFS[tariff_id]
            company = get_user_company(user_id)
            
            # Устанавливаем дату окончания подписки (1 месяц)
            subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
            
            with sqlite3.connect(USER_DB) as conn:
                cursor = conn.cursor()
                # Обновляем подписку пользователя
                cursor.execute("UPDATE users SET tariff = ?, subscription_end_date = ?, is_active = TRUE WHERE ID_of_user = ?", 
                              (tariff_id, subscription_end, str(user_id)))
                
                # Сохраняем информацию о платеже
                cursor.execute("""
                    INSERT INTO payments (user_id, company_name, amount, tariff, payment_date, period_start, period_end, status, payment_method, transaction_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (str(user_id), company, tariff['price'], tariff_id, 
                      datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                      datetime.now().strftime("%Y-%m-%d"),
                      subscription_end, 'completed', method, f"tx_{datetime.now().strftime('%Y%m%d%H%M%S')}"))
                
                conn.commit()
            
            # Активируем функции тарифа
            activate_tariff_features(user_id, tariff_id)
            
            bot_instance.send_message(user_id, 
                                   t(user_id, 'payment_success', 
                                     end_date=subscription_end))
            bot_instance.send_message(user_id, 
                                   t(user_id, 'tariff_activated', 
                                     tariff_name=tariff['name']))
        except Exception as e:
            logger.error(f"Ошибка в обработке успешного платежа: {e}")
            try:
                bot_instance.send_message(user_id, t(user_id, 'unknown_error'))
            except:
                pass

    def worker(message):
        try:
            user_id = str(message.from_user.id)
            company_name = message.text.strip()
            
            # Проверяем существование компании
            with sqlite3.connect(USER_DB) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM users WHERE company_name = ? AND role_of_user = 'owner'", (company_name,))
                company = cursor.fetchone()

            if company:
                owner_id = company[1]
                # Проверяем лимит работников
                if not can_add_worker(owner_id):
                    workers_limit = get_workers_limit(owner_id)
                    bot_instance.send_message(message.chat.id, 
                                           t(user_id, 'workers_limit_reached', limit=workers_limit))
                    return
                    
                user_states[user_id]["company"] = company_name
                bot_instance.send_message(message.chat.id, t(user_id, 'enter_password'))
                bot_instance.register_next_step_handler(message, enter_password)
            else:
                markup = InlineKeyboardMarkup()
                markup.add(InlineKeyboardButton("🔄 " + t(user_id, 'retry'), callback_data="retry_company"))
                markup.add(InlineKeyboardButton("❌ " + t(user_id, 'cancel'), callback_data="cancel_registration"))
                
                bot_instance.send_message(message.chat.id, t(user_id, 'company_not_found'), reply_markup=markup)
        except Exception as e:
            logger.error(f"Ошибка в обработчике работника: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
            except:
                pass
            
    @bot_instance.callback_query_handler(func=lambda call: call.data in ['retry_company', 'cancel_registration'])
    def handle_company_retry(call):
        try:
            user_id = str(call.from_user.id)
            
            if call.data == 'retry_company':
                bot_instance.send_message(call.message.chat.id, t(user_id, 'enter_company_name'))
                bot_instance.register_next_step_handler(call.message, worker)
            else:
                bot_instance.send_message(call.message.chat.id, t(user_id, 'registration_cancelled'))
                if user_id in user_states:
                    user_states.pop(user_id)
            
            delete_message_after_callback(bot_instance, call)
            bot_instance.answer_callback_query(call.id)
        except Exception as e:
            logger.error(f"Ошибка в обработчике повторной попытки компании: {e}")
            try:
                bot_instance.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
            except:
                pass

    def enter_password(message):
        try:
            worker_id = str(message.from_user.id)
            passw = message.text.strip()
            company_name = user_states[worker_id]["company"]

            with sqlite3.connect(USER_DB) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT password, ID_of_user FROM users WHERE company_name = ? AND role_of_user = 'owner'",
                               (company_name,))
                result = cursor.fetchone()

            if result and result[0] == passw:
                owner_id = result[1]
                user_states[worker_id]["password"] = passw
                pending_requests[owner_id] = worker_id

                link = f"tg://user?id={worker_id}"
                bot_instance.send_message(owner_id, t(owner_id, 'owner_approval_request', user_id=link))
                bot_instance.send_message(worker_id, t(worker_id, 'worker_waiting_approval'))
            else:
                bot_instance.send_message(message.chat.id, t(worker_id, 'invalid_password'))
                user_states.pop(worker_id, None)
        except Exception as e:
            logger.error(f"Ошибка в обработчике ввода пароля: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
            except:
                pass

    @bot_instance.message_handler(func=lambda message: str(message.from_user.id) in pending_requests.values())
    def answer_of_admin(message):
        try:
            owner_id = str(message.from_user.id)
            worker_id = pending_requests.get(owner_id)

            if not worker_id:
                bot_instance.send_message(owner_id, "⚠ " + t(owner_id, 'no_pending_requests'))
                return

            answer = message.text.strip().lower()
            company_name = user_states[worker_id]["company"]
            passw = user_states[worker_id]["password"]

            if answer in ['да', 'ha', 'yes']:
                with sqlite3.connect(USER_DB) as conn:
                    cur = conn.cursor()
                    cur.execute("INSERT INTO users (ID_of_user, company_name, role_of_user, password) VALUES (?, ?, ?, ?)",
                                (worker_id, company_name, 'worker', passw))
                    conn.commit()

                bot_instance.send_message(owner_id, t(owner_id, 'access_granted'))
                bot_instance.send_message(worker_id, t(worker_id, 'access_granted'))
            else:
                bot_instance.send_message(owner_id, t(owner_id, 'access_denied_owner'))
                bot_instance.send_message(worker_id, t(worker_id, 'access_denied'))

            pending_requests.pop(owner_id, None)
            if worker_id in user_states:
                user_states.pop(worker_id, None)
        except Exception as e:
            logger.error(f"Ошибка в обработчике ответа администратора: {e}")
            try:
                bot_instance.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))
            except:
                pass

# Настройка регистрации для всех ботов
setup_registration_handlers(bot)
setup_registration_handlers(botadd)
setup_registration_handlers(botsell)
setup_registration_handlers(botswb)
setup_registration_handlers(botswn)



# === ОБРАБОТКА ЛОГОТИПА ===
@bot.message_handler(commands=['set_logo'])
@code_required(bot)
def set_logo_command(message):
    try:
        user_id = message.from_user.id
        bot.send_message(message.chat.id, t(user_id, 'send_logo'))
        bot.register_next_step_handler(message, process_logo_upload)
    except Exception as e:
        logger.error(f"Ошибка в команде set_logo: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def process_logo_upload(message):
    try:
        user_id = message.from_user.id
        
        if message.content_type == 'photo':
            # Берем самое большое фото
            photo = message.photo[-1]
            if save_logo(user_id, photo.file_id):
                bot.send_message(message.chat.id, t(user_id, 'logo_saved'))
                save_logo_to_file(user_id)  # Сохраняем в файл для чеков
            else:
                bot.send_message(message.chat.id, t(user_id, 'logo_error'))
        elif message.content_type == 'document':
            if message.document.mime_type.startswith('image/'):
                if save_logo(user_id, message.document.file_id):
                    bot.send_message(message.chat.id, t(user_id, 'logo_saved'))
                    save_logo_to_file(user_id)
                else:
                    bot.send_message(message.chat.id, t(user_id, 'logo_error'))
            else:
                bot.send_message(message.chat.id, '❌ ' + t(user_id, 'send_image_only'))
        else:
            bot.send_message(message.chat.id, '❌ ' + t(user_id, 'send_image_only'))
    except Exception as e:
        logger.error(f"Ошибка в обработке загрузки логотипа: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

# Добавьте этот код в функцию enter_the_password_for_the_company после регистрации:
def enter_the_password_for_the_company(message):
    try:
        user_id = str(message.from_user.id)
        company_password = message.text.strip()
        company_name = user_states[user_id]["company"]

        # Создаем БД для компании
        ensure_company_tables(company_name)

        # Сохраняем пользователя
        conn = sqlite3.connect(USER_DB)
        cur = conn.cursor()
        cur.execute("INSERT INTO users (ID_of_user, company_name, role_of_user, password, main_bot_registered) VALUES (?, ?, ?, ?, ?)",
                    (user_id, company_name, 'owner', company_password, True))
        conn.commit()
        conn.close()

        # Автоматически регистрируем во всех ботах
        auto_register_in_other_bots(user_id)

        bot.send_message(message.chat.id, t(user_id, 'registration_complete'))
        
        # Предлагаем добавить логотип
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("✅ " + t(user_id, 'add_logo_prompt'), callback_data="add_logo_now"))
        markup.add(InlineKeyboardButton("⏩ " + t(user_id, 'skip'), callback_data="skip_logo"))
        
        bot.send_message(message.chat.id, t(user_id, 'add_logo_prompt'), reply_markup=markup)
        
        user_states.pop(user_id, None)
    except Exception as e:
        logger.error(f"Ошибка в функции enter_the_password_for_the_company: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

# Добавьте обработчик callback для выбора логотипа
@bot.callback_query_handler(func=lambda call: call.data in ['add_logo_now', 'skip_logo'])
def handle_logo_choice(call):
    try:
        user_id = call.from_user.id
        
        if call.data == 'add_logo_now':
            bot.send_message(call.message.chat.id, '📷 ' + t(user_id, 'send_logo'))
            bot.register_next_step_handler(call.message, process_logo_upload)
        else:
            bot.send_message(call.message.chat.id, '✅ ' + t(user_id, 'logo_skipped'))
            # После пропуска логотипа предлагаем выбрать тариф
            choose_tariff_for_owner(call.message, user_id)
        
        delete_message_after_callback(bot, call)
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в обработчике выбора логотипа: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

# Обновите функцию choose_tariff_for_owner чтобы она принимала message и user_id
def choose_tariff_for_owner(message, user_id):
    """Выбор тарифа для владельца"""
    try:
        markup = InlineKeyboardMarkup(row_width=2)
        
        for tariff_id, tariff_info in TARIFFS.items():
            price_text = f"{tariff_info['price']:,} сум/мес"
            button_text = f"{tariff_info['name']} - {price_text}"
            
            markup.add(InlineKeyboardButton(
                button_text, 
                callback_data=f"tariff_{tariff_id}"  # Новый формат
            ))

        bot.send_message(message.chat.id, t(user_id, 'choose_tariff'), reply_markup=markup)
    except Exception as e:
        logger.error(f"Ошибка выбора тарифа: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))

# === КОМАНДА ДЛЯ ИЗМЕНЕНИЯ ТАРИФА ===
@bot.message_handler(commands=['change_tariff'])
@registered_only(bot)
def change_tariff_command(message):
    try:
        user_id = message.from_user.id
        
        # Проверяем текущий тариф и дату окончания
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT tariff, subscription_end_date FROM users WHERE ID_of_user = ?", (str(user_id),))
            result = cursor.fetchone()
        
        if not result:
            bot.send_message(message.chat.id, "❌ " + t(user_id, 'not_registered'))
            return
        
        tariff_id, sub_end = result
        
        # Проверяем, закончилась ли текущая подписка
        can_change = False
        if sub_end:
            try:
                end_date = datetime.strptime(sub_end, "%Y-%m-%d")
                if datetime.now() > end_date:
                    can_change = True
                    bot.send_message(message.chat.id, "✅ Ваша подписка закончилась, можно выбрать новый тариф")
                else:
                    days_left = (end_date - datetime.now()).days
                    bot.send_message(message.chat.id, 
                                   f"⚠️ Ваша текущая подписка активна еще {days_left} дней\n"
                                   f"Вы можете изменить тариф только после окончания текущей подписки")
            except:
                can_change = True
        else:
            can_change = True
        
        if can_change:
            show_tariff_selection(message, user_id, True)
        else:
            # Показываем информацию о текущем тарифе
            tariff = TARIFFS.get(tariff_id, {})
            response = f"📊 Текущий тариф: {tariff.get('name', 'Неизвестно')}\n"
            response += f"📅 Окончание подписки: {sub_end}\n\n"
            response += "Вы можете изменить тариф после окончания текущей подписки."
            bot.send_message(message.chat.id, response)
    except Exception as e:
        logger.error(f"Ошибка в команде change_tariff: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def show_tariff_selection(message, user_id, is_change=False):
    """Показать выбор тарифов"""
    try:
        markup = InlineKeyboardMarkup(row_width=2)
        buttons = []
        
        for tariff_id, tariff_info in TARIFFS.items():
            price_text = f"{tariff_info['price']:,} сум/мес"
            workers_text = f"👥 {tariff_info['workers_limit']} работников"
            button_text = f"{tariff_info['name']}\n{price_text}\n{workers_text}"
            
            buttons.append(InlineKeyboardButton(
                button_text, 
                callback_data=f"select_tariff_{tariff_id}_{'change' if is_change else 'new'}"
            ))
        
        # Распределяем кнопки по 2 в ряд
        for i in range(0, len(buttons), 2):
            if i + 1 < len(buttons):
                markup.add(buttons[i], buttons[i+1])
            else:
                markup.add(buttons[i])
        
        title = "🔄 Выберите новый тариф:" if is_change else "🎯 Выберите тариф:"
        bot.send_message(message.chat.id, title, reply_markup=markup)
    except Exception as e:
        logger.error(f"Ошибка в функции show_tariff_selection: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))


@bot.callback_query_handler(func=lambda call: call.data.startswith('select_tariff_'))
def handle_tariff_selection(call):
    try:
        user_id = call.from_user.id
        data_parts = call.data.split('_')
        tariff_id = data_parts[2]
        action = data_parts[3]  # 'change' или 'new'
        
        if tariff_id not in TARIFFS:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        tariff = TARIFFS[tariff_id]
        
        if action == 'change':
            # Для изменения тарифа проверяем, закончилась ли текущая подписка
            with sqlite3.connect(USER_DB) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT subscription_end_date FROM users WHERE ID_of_user = ?", (str(user_id),))
                result = cursor.fetchone()
            
            if result and result[0]:
                try:
                    end_date = datetime.strptime(result[0], "%Y-%m-%d")
                    if datetime.now() <= end_date:
                        bot.answer_callback_query(call.id, "❌ Текущая подписка еще активна")
                        bot.send_message(call.message.chat.id, 
                                       "⚠️ Вы не можете изменить тариф пока текущая подписка активна.\n"
                                       "Используйте /change_tariff после окончания подписки.")
                        return
                except:
                    pass
        
        # Сохраняем выбор тарифа
        payment_sessions[user_id] = {
            'tariff': tariff_id,
            'is_change': action == 'change'
        }
        
        # Показываем методы оплаты с правильными callback_data
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("💳 Click", callback_data=f"pay_method_click_{tariff_id}"))
        markup.add(InlineKeyboardButton("💳 Payme", callback_data=f"pay_method_payme_{tariff_id}"))
        markup.add(InlineKeyboardButton("💳 Uzcard", callback_data=f"pay_method_uzcard_{tariff_id}"))
        markup.add(InlineKeyboardButton("💳 Humo", callback_data=f"pay_method_humo_{tariff_id}"))
        markup.add(InlineKeyboardButton("❌ " + t(user_id, 'cancel'), callback_data="cancel_payment"))
        
        action_text = "изменения" if action == 'change' else "активации"
        bot.send_message(call.message.chat.id, 
                       f"💳 Оплата для {action_text} тарифа: {tariff['name']}\n"
                       f"Сумма: {tariff['price']:,} сум\n\n"
                       f"Выберите способ оплаты:",
                       reply_markup=markup)
        
        delete_message_after_callback(bot, call)
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в обработчике выбора тарифа: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass


@bot.callback_query_handler(func=lambda call: call.data.startswith('pay_method_'))
def process_payment_method_selection(call):
    try:
        logger.info(f"Callback data received: {call.data}")
        user_id = call.from_user.id
        data = call.data.replace('pay_method_', '')
        
        if data == 'cancel_payment':
            bot.send_message(call.message.chat.id, t(user_id, 'payment_canceled'))
            delete_message_after_callback(bot, call)
            bot.answer_callback_query(call.id)
            return
        
        # Правильный парсинг данных - метод и tariff_id разделены первым подчеркиванием
        parts = data.split('_', 1)  # Разделяем только по первому подчеркиванию
        if len(parts) < 2:
            bot.answer_callback_query(call.id, "❌ Ошибка формата данных")
            return
            
        method = parts[0]
        tariff_id = parts[1]  # Все что после первого подчеркивания - это tariff_id
        
        tariff = TARIFFS.get(tariff_id)
        
        if not tariff:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        # Сохраняем метод оплаты
        if user_id in payment_sessions:
            payment_sessions[user_id]['method'] = method
        else:
            payment_sessions[user_id] = {'method': method, 'tariff': tariff_id}
        
        # Удаляем сообщение с кнопками
        delete_message_after_callback(bot, call)
        
        # Имитируем обработку платежа
        bot.send_message(call.message.chat.id, t(user_id, 'payment_processing'))
        
        # В реальном проекте здесь будет интеграция с платежной системой
        time.sleep(2)
        
        # Определяем тип операции
        is_renewal = payment_sessions[user_id].get('is_renewal', False)
        is_change = payment_sessions[user_id].get('is_change', False)
        
        process_tariff_payment_renewal(user_id, tariff_id, method, is_renewal, is_change)
        
        bot.answer_callback_query(call.id, t(user_id, 'payment_processed'))
    except Exception as e:
        logger.error(f"Ошибка в обработчике метода платежа: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass
        
@bot.callback_query_handler(func=lambda call: call.data == 'cancel_payment')
def handle_cancel_payment(call):
    try:
        user_id = call.from_user.id
        bot.send_message(call.message.chat.id, t(user_id, 'payment_canceled'))
        delete_message_after_callback(bot, call)
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в обработчике отмены платежа: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass


def process_tariff_payment(user_id, tariff_id, method, is_change=False):
    """Обработка оплата тарифа"""
    try:
        tariff = TARIFFS[tariff_id]
        company = get_user_company(user_id)
        
        # Устанавливаем дату окончания подписки (1 месяц)
        subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
        
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            
            # Обновляем подписку пользователя
            cursor.execute("UPDATE users SET tariff = ?, subscription_end_date = ?, is_active = TRUE WHERE ID_of_user = ?", 
                          (tariff_id, subscription_end, str(user_id)))
            
            # Сохраняем информацию о платеже
            cursor.execute("""
                INSERT INTO payments (user_id, company_name, amount, tariff, payment_date, period_start, period_end, status, payment_method, transaction_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (str(user_id), company, tariff['price'], tariff_id, 
                  datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                  datetime.now().strftime("%Y-%m-%d"),
                  subscription_end, 'completed', method, f"tx_{datetime.now().strftime('%Y%m%d%H%M%S')}"))
            
            conn.commit()
        
        # Активируем функции тарифа
        activate_tariff_features(user_id, tariff_id)
        
        action_text = "изменен" if is_change else "активирован"
        bot.send_message(user_id, 
                       f"✅ Тариф успешно {action_text}!\n"
                       f"📊 Тариф: {tariff['name']}\n"
                       f"📅 Действует до: {subscription_end}\n"
                       f"💳 Сумма: {tariff['price']:,} сум")
        
        # Если это изменение тарифа, уведомляем о возможных изменениях в доступных функциях
        if is_change:
            bot.send_message(user_id,
                           "ℹ️ Изменения в тарифе могут повлиять на:\n"
                           "• Доступные боты и функции\n"
                           "• Лимит работников\n"
                           "• Доступные возможности\n\n"
                           "Используйте /mytariff для просмотра текущих возможностей.")
    except Exception as e:
        logger.error(f"Ошибка в обработке оплаты тарифа: {e}")
        bot.send_message(user_id, t(user_id, 'unknown_error'))


# Обновляем обработчик выбора тарифа
@bot.callback_query_handler(func=lambda call: call.data.startswith(CALLBACK_PREFIXES['tariff_select']))
def handle_tariff_selection(call):
    try:
        user_id = call.from_user.id
        tariff_id = call.data.replace(CALLBACK_PREFIXES['tariff_select'], '')
        
        if tariff_id not in TARIFFS:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        tariff = TARIFFS[tariff_id]
        
        # Сохраняем в сессии
        payment_sessions[user_id] = {
            'tariff': tariff_id,
            'action': 'new'  # Новая подписка
        }
        
        # Показываем методы оплаты
        show_payment_methods(call, user_id, tariff_id)
        
    except Exception as e:
        logger.error(f"Ошибка выбора тарифа: {e}")
        bot.answer_callback_query(call.id, t(user_id, 'unknown_error'))

# Обновляем обработчик продления
@bot.callback_query_handler(func=lambda call: call.data.startswith(CALLBACK_PREFIXES['renew_tariff']))
def handle_renewal(call):
    try:
        user_id = call.from_user.id
        tariff_id = call.data.replace(CALLBACK_PREFIXES['renew_tariff'], '')
        
        if tariff_id not in TARIFFS:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        # Сохраняем в сессии с флагом продления
        payment_sessions[user_id] = {
            'tariff': tariff_id,
            'action': 'renew'  # Продление
        }
        
        # Показываем методы оплаты
        show_payment_methods(call, user_id, tariff_id)
        
    except Exception as e:
        logger.error(f"Ошибка продления: {e}")
        bot.answer_callback_query(call.id, t(user_id, 'unknown_error'))

# Обработчик методов оплаты
@bot.callback_query_handler(func=lambda call: call.data.startswith(CALLBACK_PREFIXES['payment_method']))
def handle_payment_method(call):
    try:
        user_id = call.from_user.id
        method = call.data.replace(CALLBACK_PREFIXES['payment_method'], '')
        
        if method == 'cancel':
            bot.send_message(call.message.chat.id, t(user_id, 'payment_canceled'))
            delete_message_after_callback(bot, call)
            bot.answer_callback_query(call.id)
            return
        
        # Получаем данные из сессии
        session_data = payment_sessions.get(user_id, {})
        tariff_id = session_data.get('tariff')
        action = session_data.get('action', 'new')
        
        if not tariff_id:
            bot.answer_callback_query(call.id, "❌ Сессия платежа не найдена")
            return
        
        tariff = TARIFFS.get(tariff_id)
        if not tariff:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        # Удаляем сообщение с кнопками
        delete_message_after_callback(bot, call)
        
        # Имитируем обработку платежа
        bot.send_message(call.message.chat.id, t(user_id, 'payment_processing'))
        time.sleep(2)
        
        # Обрабатываем платеж
        process_tariff_payment(user_id, tariff_id, method, action)
        
        bot.answer_callback_query(call.id, t(user_id, 'payment_processed'))
        
    except Exception as e:
        logger.error(f"Ошибка в обработчике метода платежа: {e}")
        bot.answer_callback_query(call.id, t(user_id, 'unknown_error'))

# Обработчик отмены
@bot.callback_query_handler(func=lambda call: call.data == CALLBACK_PREFIXES['cancel'])
def handle_cancel(call):
    try:
        user_id = call.from_user.id
        bot.send_message(call.message.chat.id, t(user_id, 'payment_canceled'))
        delete_message_after_callback(bot, call)
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка отмены: {e}")
        bot.answer_callback_query(call.id, t(user_id, 'unknown_error'))

def show_payment_methods(call, user_id, tariff_id):
    """Показать методы оплаты"""
    try:
        tariff = TARIFFS.get(tariff_id)
        if not tariff:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        markup = InlineKeyboardMarkup(row_width=2)
        
        # Кнопки методов оплаты
        methods = [
            ("💳 Click", "click"),
            ("💳 Payme", "payme"), 
            ("💳 Uzcard", "uzcard"),
            ("💳 Humo", "humo")
        ]
        
        for text, method in methods:
            markup.add(InlineKeyboardButton(
                text, 
                callback_data=f"{CALLBACK_PREFIXES['payment_method']}{method}"
            ))
        
        # Кнопка отмены
        markup.add(InlineKeyboardButton(
            "❌ Отмена", 
            callback_data=CALLBACK_PREFIXES['cancel']
        ))
        
        # Получаем действие из сессии
        session_data = payment_sessions.get(user_id, {})
        action = session_data.get('action', 'new')
        action_text = "продления" if action == 'renew' else "активации"
        
        bot.send_message(
            call.message.chat.id,
            f"💳 Оплата для {action_text} тарифа: {tariff['name']}\n"
            f"Сумма: {tariff['price']:,} сум\n\n"
            f"Выберите способ оплаты:",
            reply_markup=markup
        )
        
        delete_message_after_callback(bot, call)
        bot.answer_callback_query(call.id)
        
    except Exception as e:
        logger.error(f"Ошибка показа методов оплаты: {e}")

def choose_tariff_for_owner(message, user_id):
    """Выбор тарифа для владельца"""
    try:
        markup = InlineKeyboardMarkup(row_width=2)
        
        for tariff_id, tariff_info in TARIFFS.items():
            price_text = f"{tariff_info['price']:,} сум/мес"
            workers_text = f"👥 {tariff_info['workers_limit']}"
            button_text = f"{tariff_info['name']}\n{price_text}\n{workers_text}"
            
            markup.add(InlineKeyboardButton(
                button_text, 
                callback_data=f"{CALLBACK_PREFIXES['tariff_select']}{tariff_id}"
            ))

        bot.send_message(message.chat.id, t(user_id, 'choose_tariff'), reply_markup=markup)
    except Exception as e:
        logger.error(f"Ошибка выбора тарифа: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))

# Обновляем команду /pay
@bot.message_handler(commands=['pay'])
@registered_only(bot)
def pay_command(message):
    try:
        user_id = message.from_user.id

        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT tariff, subscription_end_date, is_active FROM users WHERE ID_of_user = ?", (str(user_id),))
            result = cursor.fetchone()

        if not result:
            bot.send_message(message.chat.id, t(user_id, 'select_tariff_first'))
            choose_tariff_for_owner(message, user_id)
            return

        tariff_id, sub_end, is_active = result
        
        if sub_end:
            try:
                end_date = datetime.strptime(sub_end, "%Y-%m-%d")
                days_left = (end_date - datetime.now()).days
                if days_left > 0:
                    # Подписка активна → предлагаем продлить текущий тариф


                    
                    bot.send_message(
                        message.chat.id,
                        f"✅ {t(user_id, 'subscription_active')}\n"
                        f"📅 {t(user_id, 'ends_on')}: {sub_end}\n"
                        f"⏳ {t(user_id, 'days_left')}: {days_left}\n\n"
                        f"{t(user_id, 'renewal_option')} — {TARIFFS.get(tariff_id, {}).get('price', 0):,} сум"
                    )
                    return
            except:
                pass

        # Если подписка неактивна → обычный выбор тарифа
        choose_tariff_for_owner(message, user_id)
    except Exception as e:
        logger.error(f"Ошибка в команде pay: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def process_tariff_payment(user_id, tariff_id, method, action):
    """Обработка платежа"""
    try:
        tariff = TARIFFS[tariff_id]
        company = get_user_company(user_id)
        
        if not company:
            bot.send_message(user_id, t(user_id, 'company_not_found'))
            return
        
        # Устанавливаем дату окончания подписки
        if action == 'renew':
            # Для продления: добавляем 30 дней к текущей дате окончания
            with sqlite3.connect(USER_DB) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT subscription_end_date FROM users WHERE ID_of_user = ?", (str(user_id),))
                result = cursor.fetchone()
                
                if result and result[0]:
                    try:
                        current_end_date = datetime.strptime(result[0], "%Y-%m-%d")
                        subscription_end = (current_end_date + timedelta(days=30)).strftime("%Y-%m-%d")
                    except:
                        subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
                else:
                    subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
        else:
            # Новая подписка: 30 дней с текущей даты
            subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
        
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            
            # Обновляем подписку пользователя
            cursor.execute(
                "UPDATE users SET tariff = ?, subscription_end_date = ?, is_active = TRUE WHERE ID_of_user = ?", 
                (tariff_id, subscription_end, str(user_id))
            )
            
            # Сохраняем информацию о платеже
            cursor.execute("""
                INSERT INTO payments (user_id, company_name, amount, tariff, payment_date, period_start, period_end, status, payment_method, transaction_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                str(user_id), company, tariff['price'], tariff_id,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                datetime.now().strftime("%Y-%m-%d"),
                subscription_end, 'completed', method, 
                f"tx_{datetime.now().strftime('%Y%m%d%H%M%S')}"
            ))
            
            conn.commit()
        
        # Активируем функции тарифа
        activate_tariff_features(user_id, tariff_id)
        
        action_text = "продлена" if action == 'renew' else "активирована"
        bot.send_message(
            user_id,
            f"✅ Подписка успешно {action_text}!\n"
            f"📊 Тариф: {tariff['name']}\n"
            f"📅 Действует до: {subscription_end}\n"
            f"💳 Сумма: {tariff['price']:,} сум\n"
            f"🔧 Метод: {method}"
        )
        
    except Exception as e:
        logger.error(f"Ошибка обработки платежа: {e}")
        bot.send_message(user_id, t(user_id, 'unknown_error'))

@bot.callback_query_handler(func=lambda call: call.data.startswith("renew_"))
def handle_subscription_renew(call):
    try:
        user_id = call.from_user.id
        tariff_id = call.data.replace("renew_", "")
        
        if tariff_id not in TARIFFS:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        # Сохраняем информацию о продлении
        payment_sessions[user_id] = {
            'tariff': tariff_id,
            'is_renewal': True
        }
        
        # Показываем методы оплаты с правильными callback_data
        tariff = TARIFFS[tariff_id]
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("💳 Click", callback_data=f"pay_method_click_{tariff_id}"))
        markup.add(InlineKeyboardButton("💳 Payme", callback_data=f"pay_method_payme_{tariff_id}"))
        markup.add(InlineKeyboardButton("💳 Uzcard", callback_data=f"pay_method_uzcard_{tariff_id}"))
        markup.add(InlineKeyboardButton("💳 Humo", callback_data=f"pay_method_humo_{tariff_id}"))
        markup.add(InlineKeyboardButton("❌ " + t(user_id, 'cancel'), callback_data="pay_method_cancel_payment"))
        
        bot.send_message(call.message.chat.id,
                       f"💳 Оплата для продления тарифа: {tariff['name']}\n"
                       f"Сумма: {tariff['price']:,} сум\n\n"
                       f"Выберите способ оплаты:",
                       reply_markup=markup)
        
        delete_message_after_callback(bot, call)
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в обработчике продления подписки: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

@bot.callback_query_handler(func=lambda call: call.data == 'change_tariff_pay')
def handle_change_tariff_pay(call):
    try:
        user_id = call.from_user.id
        # Удаляем сообщение с кнопками
        delete_message_after_callback(bot, call)
        choose_tariff_for_owner(call.message, user_id)
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в обработчике смены тарифа: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

@bot.message_handler(commands=['language'])
@code_required(bot)
def change_language(message):
    try:
        user_id = message.from_user.id
        markup = ReplyKeyboardMarkup(resize_keyboard=True)
        markup.add(KeyboardButton("🇷🇺 Русский"), KeyboardButton("🇺🇿 O'zbek"))
        bot.send_message(message.chat.id, t(user_id, 'choose_language'), reply_markup=markup)
        bot.register_next_step_handler(message, process_language_change)
    except Exception as e:
        logger.error(f"Ошибка в команде language: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def process_language_change(message):
    try:
        user_id = message.from_user.id
        if message.text == "🇷🇺 Русский":
            set_user_language(user_id, 'ru')
            bot.send_message(message.chat.id, t(user_id, 'language_set', language="Русский"))
        else:
            set_user_language(user_id, 'uz')
            bot.send_message(message.chat.id, t(user_id, 'language_set', language="O'zbek"))
    except Exception as e:
        logger.error(f"Ошибка в обработке смены языка: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def show_payment_methods(call, user_id, tariff_id):
    """Показать методы оплаты"""
    try:
        tariff = TARIFFS.get(tariff_id)
        if not tariff:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("💳 Click", callback_data=f"method_click"))
        markup.add(InlineKeyboardButton("💳 Payme", callback_data=f"method_payme"))
        markup.add(InlineKeyboardButton("💳 Uzcard", callback_data=f"method_uzcard"))
        markup.add(InlineKeyboardButton("💳 Humo", callback_data=f"method_humo"))
        markup.add(InlineKeyboardButton("❌ Отмена", callback_data="method_cancel"))
        
        bot.send_message(
            call.message.chat.id,
            f"💳 Оплата тарифа: {tariff['name']}\n"
            f"Сумма: {tariff['price']:,} сум\n\n"
            f"Выберите способ оплаты:",
            reply_markup=markup
        )
        
        delete_message_after_callback(bot, call)
        bot.answer_callback_query(call.id)
        
    except Exception as e:
        logger.error(f"Ошибка показа методов оплаты: {e}")



# Обновленная функция обработки платежей для продления
@bot.callback_query_handler(func=lambda call: call.data.startswith('method_'))
def handle_payment_method(call):
    try:
        user_id = call.from_user.id
        method = call.data.replace('method_', '')
        
        if method == 'cancel':
            bot.send_message(call.message.chat.id, t(user_id, 'payment_canceled'))
            delete_message_after_callback(bot, call)
            bot.answer_callback_query(call.id)
            return
        
        # Получаем данные из сессии
        session_data = payment_sessions.get(user_id, {})
        tariff_id = session_data.get('tariff')
        
        if not tariff_id:
            bot.answer_callback_query(call.id, "❌ Сессия платежа не найдена")
            return
        
        tariff = TARIFFS.get(tariff_id)
        if not tariff:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        # Обновляем сессию
        payment_sessions[user_id]['method'] = method
        
        # Удаляем сообщение с кнопками
        delete_message_after_callback(bot, call)
        
        # Имитируем обработку платежа
        bot.send_message(call.message.chat.id, t(user_id, 'payment_processing'))
        time.sleep(2)
        
        # Обрабатываем платеж
        process_tariff_payment_simple(user_id, tariff_id, method)
        
        bot.answer_callback_query(call.id, t(user_id, 'payment_processed'))
        
    except Exception as e:
        logger.error(f"Ошибка в обработчике метода платежа: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

def process_tariff_payment_simple(user_id, tariff_id, method):
    """Упрощенная обработка платежа"""
    try:
        tariff = TARIFFS[tariff_id]
        company = get_user_company(user_id)
        
        if not company:
            bot.send_message(user_id, t(user_id, 'company_not_found'))
            return
        
        # Устанавливаем дату окончания подписки (1 месяц)
        subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
        
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            
            # Обновляем подписку пользователя
            cursor.execute(
                "UPDATE users SET tariff = ?, subscription_end_date = ?, is_active = TRUE WHERE ID_of_user = ?", 
                (tariff_id, subscription_end, str(user_id))
            )
            
            # Сохраняем информацию о платеже
            cursor.execute("""
                INSERT INTO payments (user_id, company_name, amount, tariff, payment_date, period_start, period_end, status, payment_method, transaction_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                str(user_id), company, tariff['price'], tariff_id,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                datetime.now().strftime("%Y-%m-%d"),
                subscription_end, 'completed', method, 
                f"tx_{datetime.now().strftime('%Y%m%d%H%M%S')}"
            ))
            
            conn.commit()
        
        # Активируем функции тарифа
        activate_tariff_features(user_id, tariff_id)
        
        bot.send_message(
            user_id,
            f"✅ Платеж успешно завершен!\n"
            f"📊 Тариф: {tariff['name']}\n"
            f"📅 Действует до: {subscription_end}\n"
            f"💳 Сумма: {tariff['price']:,} сум\n"
            f"🔧 Метод: {method}"
        )
        
    except Exception as e:
        logger.error(f"Ошибка обработки платежа: {e}")
        bot.send_message(user_id, t(user_id, 'unknown_error'))

@bot.callback_query_handler(func=lambda call: call.data.startswith('tariff_'))
def handle_tariff_selection_simple(call):
    try:
        user_id = call.from_user.id
        tariff_id = call.data.replace('tariff_', '')
        
        if tariff_id not in TARIFFS:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        tariff = TARIFFS[tariff_id]
        
        # Сохраняем в сессии
        payment_sessions[user_id] = {'tariff': tariff_id}
        
        # Показываем методы оплаты
        show_payment_methods(call, user_id, tariff_id)
        
    except Exception as e:
        logger.error(f"Ошибка выбора тарифа: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass



def process_payment_success(user_id, tariff_id, method):
    """Обработка успешного платежа"""
    try:
        tariff = TARIFFS[tariff_id]
        company = get_user_company(user_id)
        
        # Устанавливаем дату окончания подписки (1 месяц)
        subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
        
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            # Обновляем подписку пользователя
            cursor.execute("UPDATE users SET tariff = ?, subscription_end_date = ?, is_active = TRUE WHERE ID_of_user = ?", 
                          (tariff_id, subscription_end, str(user_id)))
            
            # Сохраняем информацию о платеже
            cursor.execute("""
                INSERT INTO payments (user_id, company_name, amount, tariff, payment_date, period_start, period_end, status, payment_method, transaction_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (str(user_id), company, tariff['price'], tariff_id, 
                  datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                  datetime.now().strftime("%Y-%m-%d"),
                  subscription_end, 'completed', method, f"tx_{datetime.now().strftime('%Y%m%d%H%M%S')}"))
            
            conn.commit()
        
        # Активируем функции тарифа
        activate_tariff_features(user_id, tariff_id)
        
        bot.send_message(user_id, 
                       t(user_id, 'payment_success', 
                         end_date=subscription_end))
        bot.send_message(user_id, 
                       t(user_id, 'tariff_activated', 
                         tariff_name=tariff['name']))
    except Exception as e:
        logger.error(f"Ошибка в обработке успешного платежа: {e}")
        bot.send_message(user_id, t(user_id, 'unknown_error'))

@bot.callback_query_handler(func=lambda call: call.data.startswith('pay_'))
def handle_payment_init(call):
    try:
        user_id = call.from_user.id
        data = call.data.replace('pay_', '')
        
        if data == 'cancel':
            bot.send_message(call.message.chat.id, t(user_id, 'payment_canceled'))
            delete_message_after_callback(bot, call)
            bot.answer_callback_query(call.id)
            return
        
        # Сохраняем tariff_id в сессии
        payment_sessions[user_id] = {'tariff': data}
        
        # Показываем методы оплаты
        show_payment_methods(call, user_id, data)
        
    except Exception as e:
        logger.error(f"Ошибка в обработчике инициализации платежа: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

def process_tariff_payment_renewal(user_id, tariff_id, method, is_renewal=False, is_change=False):
    """Обработка оплаты тарифа с учетом продления"""
    try:
        tariff = TARIFFS[tariff_id]
        company = get_user_company(user_id)
        
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            
            if is_renewal:
                # Продление: добавляем 30 дней к текущей дате окончания
                cursor.execute("SELECT subscription_end_date FROM users WHERE ID_of_user = ?", (str(user_id),))
                result = cursor.fetchone()
                
                if result and result[0]:
                    try:
                        current_end_date = datetime.strptime(result[0], "%Y-%m-%d")
                        # Если текущая дата окончания в будущем, продлеваем от нее
                        if current_end_date > datetime.now():
                            subscription_end = (current_end_date + timedelta(days=30)).strftime("%Y-%m-%d")
                        else:
                            # Если подписка уже истекла, начинаем с текущей даты
                            subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
                    except:
                        subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
                else:
                    subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
            else:
                # Новая подписка или смена тарифа: 30 дней с текущей даты
                subscription_end = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
            
            # Обновляем подписку пользователя
            cursor.execute("UPDATE users SET tariff = ?, subscription_end_date = ?, is_active = TRUE WHERE ID_of_user = ?", 
                          (tariff_id, subscription_end, str(user_id)))
            
            # Сохраняем информацию о платеже
            payment_type = "renewal" if is_renewal else "new"
            if is_change:
                payment_type = "change"
                
            cursor.execute("""
                INSERT INTO payments (user_id, company_name, amount, tariff, payment_date, period_start, period_end, status, payment_method, transaction_id, payment_type)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (str(user_id), company, tariff['price'], tariff_id, 
                  datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                  datetime.now().strftime("%Y-%m-%d"),
                  subscription_end, 'completed', method, 
                  f"tx_{datetime.now().strftime('%Y%m%d%H%M%S')}", payment_type))
            
            conn.commit()
        
        # Активируем функции тарифа
        activate_tariff_features(user_id, tariff_id)
        
        if is_renewal:
            bot.send_message(user_id, 
                           t(user_id, 'renewal_success', end_date=subscription_end))
        elif is_change:
            bot.send_message(user_id, 
                           f"✅ Тариф успешно изменен!\n📊 Тариф: {tariff['name']}\n📅 Действует до: {subscription_end}")
        else:
            bot.send_message(user_id, 
                           t(user_id, 'payment_success', end_date=subscription_end))
        
        bot.send_message(user_id, 
                       t(user_id, 'tariff_activated', tariff_name=tariff['name']))
        
        # Если это изменение тарифа, уведомляем о возможных изменениях
        if is_change:
            bot.send_message(user_id,
                           "ℹ️ Изменения в тарифе могут повлиять на:\n"
                           "• Доступные боты и функции\n"
                           "• Лимит работников\n"
                           "• Доступные возможности\n\n"
                           "Используйте /mytariff для просмотра текущих возможностей.")
    except Exception as e:
        logger.error(f"Ошибка в обработке оплаты тарифа с продлением: {e}")
        bot.send_message(user_id, t(user_id, 'unknown_error'))

# Также обновите функцию choose_tariff_for_owner чтобы использовать новую систему
def choose_tariff_for_owner(message, user_id):
    """Выбор тарифа для владельца"""
    try:
        markup = InlineKeyboardMarkup(row_width=2)
        
        for tariff_id, tariff_info in TARIFFS.items():
            price_text = f"{tariff_info['price']:,} сум/мес"
            button_text = f"{tariff_info['name']} - {price_text}"
            
            markup.add(InlineKeyboardButton(
                button_text, 
                callback_data=f"tariff_{tariff_id}"  # Новый формат
            ))

        bot.send_message(message.chat.id, t(user_id, 'choose_tariff'), reply_markup=markup)
    except Exception as e:
        logger.error(f"Ошибка выбора тарифа: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))

# Добавьте обработку команды /tariff для показа текущего тарифа с возможностью изменения

@bot.callback_query_handler(func=lambda call: call.data == 'show_all_tariffs')
def show_all_tariffs_handler(call):
    try:
        user_id = call.from_user.id
        delete_message_after_callback(bot, call)
        show_tariff_selection(call.message, user_id, False)
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в обработчике показа всех тарифов: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

@bot.callback_query_handler(func=lambda call: call.data.startswith('renew_'))
def handle_renewal_simple(call):
    try:
        user_id = call.from_user.id
        tariff_id = call.data.replace('renew_', '')
        
        if tariff_id not in TARIFFS:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        # Сохраняем в сессии с флагом продления
        payment_sessions[user_id] = {'tariff': tariff_id, 'is_renewal': True}
        
        # Показываем методы оплаты
        show_payment_methods(call, user_id, tariff_id)
        
    except Exception as e:
        logger.error(f"Ошибка продления: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

@bot.callback_query_handler(func=lambda call: call.data == 'pay_subscription')
def handle_pay_subscription(call):
    try:
        user_id = call.from_user.id
        
        # Получаем текущий тариф пользователя
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT tariff FROM users WHERE ID_of_user = ?", (str(user_id),))
            result = cursor.fetchone()
        
        if not result:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'not_registered'))
            return
        
        tariff_id = result[0]
        if tariff_id not in TARIFFS:
            bot.answer_callback_query(call.id, "❌ " + t(user_id, 'invalid_tariff'))
            return
        
        # Сохраняем информацию о платеже
        payment_sessions[user_id] = {'tariff': tariff_id}
        
        # Показываем методы оплаты с правильными callback_data
        tariff = TARIFFS[tariff_id]
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("💳 Click", callback_data=f"pay_method_click_{tariff_id}"))
        markup.add(InlineKeyboardButton("💳 Payme", callback_data=f"pay_method_payme_{tariff_id}"))
        markup.add(InlineKeyboardButton("💳 Uzcard", callback_data=f"pay_method_uzcard_{tariff_id}"))
        markup.add(InlineKeyboardButton("💳 Humo", callback_data=f"pay_method_humo_{tariff_id}"))
        markup.add(InlineKeyboardButton("❌ " + t(user_id, 'cancel'), callback_data="cancel_payment"))
        
        bot.send_message(call.message.chat.id,
                       t(user_id, 'payment_info', 
                         tariff_name=tariff['name'], 
                         amount=tariff['price']),
                       reply_markup=markup)
        
        delete_message_after_callback(bot, call)
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в обработчике оплаты подписки: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass
@bot.callback_query_handler(func=lambda call: call.data == 'change_tariff_option')
def change_tariff_option(call):
    try:
        user_id = call.from_user.id
        delete_message_after_callback(bot, call)
        bot.send_message(call.message.chat.id, "🔄 Для изменения тарифа используйте команду /change_tariff")
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в обработчике смены тарифа: {e}")
        try:
            bot.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

@bot.message_handler(commands=['mytariff'])
@code_required(bot)
def my_tariff(message):
    try:
        user_id = message.from_user.id
        
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT tariff, subscription_end_date, is_active FROM users WHERE ID_of_user = ?", (str(user_id),))
            result = cursor.fetchone()
        
        if not result:
            bot.send_message(message.chat.id, "❌ " + t(user_id, 'tariff_info_not_found'))
            return
        
        tariff_id, sub_end, is_active = result
        tariff = TARIFFS.get(tariff_id, {})
        
        text = f"📊 {t(user_id, 'current_tariff')}: {tariff.get('name', 'Неизвестно')}\n"
        text += f"💳 {t(user_id, 'price')}: {tariff.get('price', 0):,} {t(user_id, 'sum_month')}\n"
        text += f"🔹 {t(user_id, 'status')}: {'✅ ' + t(user_id, 'active') if is_active else '❌ ' + t(user_id, 'inactive')}\n\n"
        
        if sub_end:
            text += f"📅 {t(user_id, 'subscription_until')}: {sub_end}\n"
        
        # Информация о работниках
        current_workers = get_current_workers_count(user_id)
        workers_limit = get_workers_limit(user_id)
        text += f"👥 {t(user_id, 'workers')}: {current_workers}/{workers_limit}\n\n"
        
        text += f"✅ {t(user_id, 'available_features')}:\n"
        for feature in tariff.get('features', []):
            text += f"   • {feature}\n"
        
        if not is_active:
            text += f"\n❌ {t(user_id, 'activate_with_pay')}"
        
        bot.send_message(message.chat.id, text)
    except Exception as e:
        logger.error(f"Ошибка в команде mytariff: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

@bot.message_handler(commands=['payment_history'])
@code_required(bot)
def payment_history(message):
    try:
        user_id = message.from_user.id
        
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT payment_date, amount, tariff, status, payment_method 
                FROM payments 
                WHERE user_id = ? 
                ORDER BY payment_date DESC
            """, (str(user_id),))
            payments = cursor.fetchall()
        
        if not payments:
            bot.send_message(message.chat.id, "📝 " + t(user_id, 'payment_history_empty'))
            return
        
        text = "📝 " + t(user_id, 'payment_history') + ":\n\n"
        for payment_date, amount, tariff, status, method in payments:
            text += f"📅 {payment_date}\n"
            text += f"   💰 {t(user_id, 'amount')}: {amount:,} {t(user_id, 'sum')}\n"
            text += f"   📊 {t(user_id, 'tariff')}: {TARIFFS.get(tariff, {}).get('name', tariff)}\n"
            text += f"   🔹 {t(user_id, 'status')}: {status}\n"
            text += f"   💳 {t(user_id, 'method')}: {method}\n\n"
        
        bot.send_message(message.chat.id, text)
    except Exception as e:
        logger.error(f"Ошибка в команде payment_history: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

# === СИСТЕМА НАПОМИНАНИЙ ===
def check_subscriptions():
    """Проверить активные подписки"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT ID_of_user, company_name, tariff, subscription_end_date FROM users WHERE is_active = TRUE")
            users = cursor.fetchall()
        
        for user_id, company, tariff_id, sub_end in users:
            user_id_int = int(user_id)
            
            # Проверяем подписку
            if sub_end:
                try:
                    end_date = datetime.strptime(sub_end, "%Y-%m-%d")
                    if datetime.now() > end_date:
                        deactivate_user(user_id_int)
                    elif (end_date - datetime.now()).days <= 7:
                        send_reminder(user_id_int, tariff_id, sub_end, 'subscription')
                except:
                    pass
    except Exception as e:
        logger.error(f"Ошибка при проверке подписок: {e}")

def deactivate_user(user_id):
    """Деактивировать пользователя"""
    try:
        with sqlite3.connect(USER_DB) as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET is_active = FALSE WHERE ID_of_user = ?", (str(user_id),))
            conn.commit()
        
        try:
            bot.send_message(user_id, t(user_id, 'subscription_expired'))
        except Exception as e:
            logger.error(f"Ошибка отправки сообщения пользователю {user_id}: {e}")
    except Exception as e:
        logger.error(f"Ошибка деактивации пользователя: {e}")

def send_reminder(user_id, tariff_id, end_date, reminder_type):
    """Отправить напоминание"""
    try:
        tariff = TARIFFS.get(tariff_id, {})
        
        try:
            if reminder_type == 'subscription':
                bot.send_message(user_id, 
                               f"⏰ {t(user_id, 'subscription_ends')} '{tariff.get('name', '')}' \n"
                               f"{t(user_id, 'ends_on')} {end_date}.\n\n"
                               f"💳 {t(user_id, 'renewal_price')}: {tariff.get('price', 0):,} {t(user_id, 'sum')}\n"
                               f"{t(user_id, 'use_pay_to_renew')}")
        except Exception as e:
            logger.error(f"Ошибка отправки напоминания пользователю {user_id}: {e}")
    except Exception as e:
        logger.error(f"Ошибка отправки напоминания: {e}")

def run_subscription_check():
    """Запуск проверки подписок"""
    while True:
        try:
            check_subscriptions()
            time.sleep(300)  # Проверять каждые 5 минут
        except Exception as e:
            logger.error(f"Ошибка при проверке подписок: {e}")
            time.sleep(300)

# === ОСНОВНЫЕ ОБРАБОТЧИКИ ERP ===
@bot.message_handler(commands=['add_product'])
@code_required(bot)
@basic_feature_required(bot) 
def add_product(message):
    try:
        user_id = message.from_user.id
        company = get_user_company(user_id)
        
        if not company:
            bot.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        msg = bot.send_message(message.chat.id, t(user_id, 'enter_barcode'))
        bot.register_next_step_handler(msg, process_barcode_step)
    except Exception as e:
        logger.error(f"Ошибка в команде add_product: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def process_barcode_step(message):
    try:
        user_id = message.from_user.id
        company = get_user_company(user_id)
        if not company:
            bot.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        product_id = message.text.strip()
        db_name = get_company_db_name(company)
        
        with sqlite3.connect(db_name) as conn:
            cur = conn.cursor()
            cur.execute("SELECT name, quantity FROM products WHERE product_id=?", (product_id,))
            product = cur.fetchone()

        if product:
            name, quantity = product
            msg = bot.send_message(
                message.chat.id,
                t(user_id, 'product_exists', name=name, product_id=product_id, quantity=quantity)
            )
            bot.register_next_step_handler(msg, lambda m: update_quantity_step(m, user_id, product_id, quantity))
        else:
            msg = bot.send_message(message.chat.id, t(user_id, 'enter_name'))
            bot.register_next_step_handler(msg, lambda m: process_name_step(m, user_id, product_id))
    except Exception as e:
        logger.error(f"Ошибка в обработке штрих-кода: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def update_quantity_step(message, user_id, product_id, old_quantity):
    try:
        if "-" in message.text.strip():
            bot.send_message(message.chat.id, t(user_id, 'no_permission_delete'))
        else:
            try:
                add_qty = int(message.text.strip())
            except ValueError:
                bot.send_message(message.chat.id, "❌ " + t(user_id, 'enter_number'))
                return

            company = get_user_company(user_id)
            if not company:
                bot.send_message(message.chat.id, t(user_id, 'company_not_found'))
                return
                
            db_name = get_company_db_name(company)
            with sqlite3.connect(db_name) as conn:
                cur = conn.cursor()
                cur.execute("UPDATE products SET quantity=? WHERE product_id=?", (old_quantity + add_qty, product_id))
                conn.commit()

            bot.send_message(message.chat.id, t(user_id, 'quantity_updated', old=old_quantity, new=old_quantity + add_qty))
    except Exception as e:
        logger.error(f"Ошибка в обновлении количества: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))

def process_name_step(message, user_id, product_id):
    try:
        name = message.text.strip()
        msg = bot.send_message(message.chat.id, t(user_id, 'enter_quantity'))
        bot.register_next_step_handler(msg, lambda m: process_quantity_step(m, user_id, product_id, name))
    except Exception as e:
        logger.error(f"Ошибка в обработке названия: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))

def process_quantity_step(message, user_id, product_id, name):
    try:
        if "-" in message.text.strip():
            bot.send_message(message.chat.id, t(user_id, 'no_permission_delete'))
        else:
            try:
                quantity = int(message.text.strip())
            except ValueError:
                bot.send_message(message.chat.id, "❌ " + t(user_id, 'enter_number'))
                return

            msg = bot.send_message(message.chat.id, t(user_id, 'enter_price'))
            bot.register_next_step_handler(msg, lambda m: process_price_step(m, user_id, product_id, name, quantity))
    except Exception as e:
        logger.error(f"Ошибка в обработке количества: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))

def process_price_step(message, user_id, product_id, name, quantity):
    try:
        try:
            price = int(message.text.strip())
        except ValueError:
            bot.send_message(message.chat.id, "❌ " + t(user_id, 'enter_number'))
            return

        company = get_user_company(user_id)
        if not company:
            bot.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)
        with sqlite3.connect(db_name) as conn:
            cur = conn.cursor()
            cur.execute("INSERT INTO products (product_id, name, quantity, price) VALUES (?, ?, ?, ?)", 
                        (product_id, name, quantity, price))
            conn.commit()

        bot.send_message(message.chat.id, t(user_id, 'product_added', name=name))
    except Exception as e:
        logger.error(f"Ошибка в обработке цены: {e}")
        bot.send_message(message.chat.id, t(user_id, 'unknown_error'))

@bot.message_handler(commands=['receipts'])
@code_required(bot)
@basic_feature_required(bot)
def list_receipts(message):
    try:
        user_id = message.from_user.id
        company = get_user_company(user_id)
        
        if not company:
            bot.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)
        
        try:
            with sqlite3.connect(db_name) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, date, total 
                    FROM receipts 
                    WHERE date >= date('now', '-10 days')
                    ORDER BY id DESC
                """)
                receipts = cursor.fetchall()

            if not receipts:
                bot.send_message(message.chat.id, t(user_id, 'no_receipts'))
                return

            text = t(user_id, 'receipts_list')
            for r_id, date_str, total in receipts:
                text += t(user_id, 'receipt_item', id=r_id, date=date_str, total=total)

            bot.send_message(message.chat.id, text)

        except Exception as e:
            bot.send_message(message.chat.id, f"⚠ {t(user_id, 'receipt_error')}: {e}")
    except Exception as e:
        logger.error(f"Ошибка в команде receipts: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

@bot.message_handler(commands=['start_sell'])
@code_required(bot)
@basic_feature_required(bot)
def start_sell(message):
    try:
        uid = message.from_user.id
        if current_receipts_main.get(uid):
            bot.send_message(message.chat.id, t(uid, 'sale_already'))
        else:
            current_receipts_main[uid] = []
            current_receipts_meta_main[uid] = {}
            bot.send_message(message.chat.id, t(uid, 'sale_started'))
        bot.register_next_step_handler(message, sell2)
    except Exception as e:
        logger.error(f"Ошибка в команде start_sell: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def sell2(message):
    try:
        uid = message.from_user.id
        text = (message.text or "").strip()
        
        if text.startswith("/stop"):
            stop_sell(message)
            return
            
        if text.startswith("/discount"):
            parts = text.split(maxsplit=1)
            if len(parts) > 1:
                meta = parse_discount_text(parts[1])
                if meta:
                    current_receipts_meta_main[uid]['discount'] = meta
                    subtotal, disc_val, total_after = calc_totals_for_receipt(current_receipts_main[uid], meta)
                    bot.send_message(message.chat.id, t(uid, 'discount_set', value=parts[1], subtotal=subtotal, discount=disc_val, total=total_after))
                else:
                    bot.send_message(message.chat.id, t(uid, 'discount_error'))
                return
            else:
                bot.send_message(message.chat.id, t(uid, 'enter_discount'))
                bot.register_next_step_handler(message, discount_input)
                return
        
        # Если не скидка, тогда обрабатываем как товар
        sell_product(message, uid)
    except Exception as e:
        logger.error(f"Ошибка в функции sell2: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def discount_input(message):
    try:
        uid = message.from_user.id
        text = (message.text or "").strip()
        meta = parse_discount_text(text)
        
        if not meta:
            bot.send_message(message.chat.id, t(uid, 'discount_error'))
            bot.register_next_step_handler(message, discount_input)
            return
        
        current_receipts_meta_main[uid]['discount'] = meta
        subtotal, disc_val, total_after = calc_totals_for_receipt(current_receipts_main[uid], meta)
        bot.send_message(
            message.chat.id,
            t(uid, 'discount_set', value=text, subtotal=subtotal, discount=disc_val, total=total_after)
        )
        
        # Возвращаем к вводу товаров
        bot.register_next_step_handler(message, sell2)
    except Exception as e:
        logger.error(f"Ошибка в обработке скидки: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def sell_product(message, uid):
    try:
        product_id = (message.text or "").strip()
        company = get_user_company(uid)
        
        if not company:
            bot.send_message(message.chat.id, t(uid, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)
        
        try:
            with sqlite3.connect(db_name) as conn:
                c = conn.cursor()
                c.execute("SELECT id, name, quantity, price FROM products WHERE product_id=?", (product_id,))
                products = c.fetchall()

            if not products:
                bot.send_message(message.chat.id, t(uid, 'product_not_found'))
            elif len(products) == 1:
                db_id, pname, qty, price = products[0]
                clean_price = int(str(price).replace(" ", ""))
                final_price, dperc = get_discounted_price(uid, product_id, clean_price)

                # Проверяем, есть ли товар уже в чеке
                existing_item = None
                for item in current_receipts_main[uid]:
                    if item['name'] == pname and item['base_price'] == clean_price:
                        existing_item = item
                        break

                if existing_item:
                    # Увеличиваем количество существующего товара
                    existing_item['quantity'] = existing_item.get('quantity', 1) + 1
                else:
                    # Добавляем новый товар с количеством 1
                    current_receipts_main[uid].append({
                        'name': pname,
                        'base_price': clean_price,  # Цена за единицу
                        'final_price': final_price,  # Цена за единицу со скидкой
                        'discount': dperc,
                        'quantity': 1  # Количество
                    })

                # Обновляем количество в базе данных
                if qty > 1:
                    with sqlite3.connect(db_name) as conn:
                        conn.execute("UPDATE products SET quantity=quantity-1 WHERE id=?", (db_id,))
                else:
                    with sqlite3.connect(db_name) as conn:
                        conn.execute("DELETE FROM products WHERE id=?", (db_id,))
                
                discount_text = f"(-{dperc}%)" if dperc else ""
                
                # Находим текущий элемент для отображения правильного количества
                current_item = None
                for item in current_receipts_main[uid]:
                    if item['name'] == pname and item['base_price'] == clean_price:
                        current_item = item
                        break
                
                if current_item and current_item['quantity'] > 1:
                    bot.send_message(message.chat.id, f"✅ {pname} ×{current_item['quantity']} по {final_price:,} so'm {discount_text}")
                else:
                    bot.send_message(message.chat.id, t(uid, 'product_sold', name=pname, price=final_price, discount=discount_text))

            else:
                markup = InlineKeyboardMarkup()
                for db_id, pname, qty, price in products:
                    markup.add(types.InlineKeyboardButton(
                        text=f"{pname} ({qty} шт.)",
                        callback_data=f"sell_{uid}_{db_id}"
                    ))
                bot.send_message(message.chat.id, t(uid, 'multiple_products'), reply_markup=markup)

        except Exception as e:
            bot.send_message(message.chat.id, f"⚠ {t(uid, 'error')}: {e}")
        bot.register_next_step_handler(message, sell2)
    except Exception as e:
        logger.error(f"Ошибка в продаже товара: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

@bot.callback_query_handler(func=lambda call: call.data and call.data.startswith("sell_"))
def process_sell(call):
    try:
        _, uid_str, dbid_str = call.data.split("_")
        uid, db_id = int(uid_str), int(dbid_str)
        if call.from_user.id != uid:
            bot.answer_callback_query(call.id, "❌ " + t(uid, 'not_your_receipt'))
            return

        company = get_user_company(uid)
        if not company:
            bot.answer_callback_query(call.id, "❌ " + t(uid, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)
        
        with sqlite3.connect(db_name) as conn:
            c = conn.cursor()
            c.execute("SELECT product_id, name, quantity, price FROM products WHERE id=?", (db_id,))
            row = c.fetchone()
        if not row:
            bot.answer_callback_query(call.id, "❌ " + t(uid, 'not_found'))
            return

        product_id, pname, qty, price = row
        clean_price = int(str(price).replace(" ", ""))
        final_price, dperc = get_discounted_price(uid, product_id, clean_price)

        # Проверяем, есть ли товар уже в чеке
        existing_item = None
        for item in current_receipts_main[uid]:
            if item['name'] == pname and item['base_price'] == clean_price:
                existing_item = item
                break

        if existing_item:
            # Увеличиваем количество
            existing_item['quantity'] = existing_item.get('quantity', 1) + 1
        else:
            # Добавляем новый товар
            current_receipts_main[uid].append({
                'name': pname,
                'base_price': clean_price,
                'final_price': final_price,
                'discount': dperc,
                'quantity': 1
            })

        if qty > 1:
            with sqlite3.connect(db_name) as conn:
                conn.execute("UPDATE products SET quantity=quantity-1 WHERE id=?", (db_id,))
            bot.answer_callback_query(call.id, f"✅ {pname} " + t(uid, 'sold'))
        else:
            with sqlite3.connect(db_name) as conn:
                conn.execute("DELETE FROM products WHERE id=?", (db_id,))
            bot.answer_callback_query(call.id, f"✅ {pname} " + t(uid, 'last_sold'))

        discount_text = f"(-{dperc}%)" if dperc else ""
        
        # Находим текущий элемент для отображения количества
        current_item = None
        for item in current_receipts_main[uid]:
            if item['name'] == pname and item['base_price'] == clean_price:
                current_item = item
                break
        
        if current_item and current_item['quantity'] > 1:
            bot.send_message(call.message.chat.id, f"✅ {pname} ×{current_item['quantity']} по {final_price:,} so'm {discount_text}")
        else:
            bot.send_message(call.message.chat.id, t(uid, 'product_sold', name=pname, price=final_price, discount=discount_text))
            
    except Exception as e:
        logger.error(f"Ошибка в обработке продажи: {e}")
        try:
            bot.send_message(call.message.chat.id, f"⚠ {t(uid, 'error')} {e}")
        except:
            pass
        
@bot.message_handler(commands=['stop'])
@code_required(bot)
def stop_command(message):
    try:
        if message.text.strip() == '/add':
            sell2(message)
        else:
            stop_sell(message)
    except Exception as e:
        logger.error(f"Ошибка в команде stop: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def stop_sell(message):
    try:
        uid = message.from_user.id
        rlist = current_receipts_main.get(uid, [])
        if not rlist:
            bot.send_message(message.chat.id, t(uid, 'empty_receipt'))
            return

        # Проверяем компанию пользователя
        company = get_user_company(uid)
        if not company:
            bot.send_message(message.chat.id, t(uid, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)

        discount_meta = current_receipts_meta_main.get(uid, {}).get('discount')
        subtotal, disc_val, total_after = calc_totals_for_receipt(rlist, discount_meta)
        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        dtext = ""
        if discount_meta:
            if discount_meta[0] == 'percent':
                dtext = f"{discount_meta[1]}%"
            else:
                dtext = str(discount_meta[1])

        with sqlite3.connect(db_name) as conn:
            c = conn.cursor()
            c.execute("INSERT INTO receipts (date,total,discount,items) VALUES (?,?,?,?)",
                      (date_str,total_after,dtext,str(rlist)))
            conn.commit()
            rid = c.lastrowid

        # Генерируем PDF чек
        pdf_path = generate_receipt_pdf(uid, rid, rlist, discount_meta)
        
        if pdf_path:
            with open(pdf_path, "rb") as f:
                bot.send_document(message.chat.id, f)
            try:
                os.remove(pdf_path)
            except:
                pass
        else:
            bot.send_message(message.chat.id, t(uid, 'receipt_created', id=rid, total=total_after))

        if uid in current_receipts_main:
            del current_receipts_main[uid]
        if uid in current_receipts_meta_main:
            del current_receipts_meta_main[uid]
    except Exception as e:
        logger.error(f"Ошибка в остановке продажи: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

@bot.message_handler(commands=['search_with_barcode'])
@code_required(bot)
@tariff_required('search_barcode')
def barcode_search1(message):
    try:
        bot.send_message(message.chat.id, t(message.from_user.id, 'search_barcode'))
        bot.register_next_step_handler(message, barcode_search2)
    except Exception as e:
        logger.error(f"Ошибка в команде search_with_barcode: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def barcode_search2(message):
    try:
        user_id = message.from_user.id
        product_id = message.text.strip()
        company = get_user_company(user_id)
        
        if not company:
            bot.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)
        
        with sqlite3.connect(db_name) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM products WHERE product_id = ?", (product_id,))
            product = cursor.fetchone()

        if product:
            db_id, product_code, name, quantity, price = product
            bot.send_message(
                message.chat.id,
                t(user_id, 'product_found', name=name, code=product_code, price=price, quantity=quantity)
            )
        else:
            bot.send_message(message.chat.id, t(user_id, 'product_not_found_barcode'))
    except Exception as e:
        logger.error(f"Ошибка в поиске по штрих-коду: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

@bot.message_handler(commands=['search_with_name'])  
@code_required(bot)
@tariff_required('search_name')
def name_search(message):
    try:
        bot.send_message(message.chat.id, t(message.from_user.id, 'search_name'))
        bot.register_next_step_handler(message, name_search2)
    except Exception as e:
        logger.error(f"Ошибка в команде search_with_name: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def name_search2(message):
    try:
        user_id = message.from_user.id
        product_name = message.text.strip()
        company = get_user_company(user_id)
        
        if not company:
            bot.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)
        
        with sqlite3.connect(db_name) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM products WHERE name LIKE ?", ('%' + product_name + '%',))
            products = cursor.fetchall()

        if products:
            result = t(user_id, 'products_found')
            for db_id, product_code, name, quantity, price in products:
                result += t(user_id, 'product_item', name=name, code=product_code, price=price, quantity=quantity)
            bot.send_message(message.chat.id, result)
        else:
            bot.send_message(message.chat.id, t(user_id, 'product_not_found_name'))
    except Exception as e:
        logger.error(f"Ошибка в поиске по имени: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

@bot.message_handler(commands=['discount_item'])
@code_required(bot)
@tariff_required('admin_bot')
def discount_item_start(message):
    try:
        bot.send_message(message.chat.id, t(message.from_user.id, 'enter_discount_barcode'))
        bot.register_next_step_handler(message, discount_item_getcode)
    except Exception as e:
        logger.error(f"Ошибка в команде discount_item: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def discount_item_getcode(message):
    try:
        pid = message.text.strip()
        discount_sessions[message.from_user.id] = {"pid": pid}
        bot.send_message(message.chat.id, t(message.from_user.id, 'enter_discount_percent'))
        bot.register_next_step_handler(message, discount_item_save)
    except Exception as e:
        logger.error(f"Ошибка в получении кода скидки: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def discount_item_save(message):
    try:
        try:
            perc = int(message.text.strip())
        except:
            bot.send_message(message.chat.id, "❌ " + t(message.from_user.id, 'enter_number'))
            return

        user_id = message.from_user.id
        pid = discount_sessions.get(user_id, {}).get("pid")
        if not pid:
            bot.send_message(message.chat.id, "❌ " + t(user_id, 'product_id_error'))
            return

        company = get_user_company(user_id)
        if not company:
            bot.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)

        with sqlite3.connect(db_name) as conn:
            conn.execute("INSERT OR REPLACE INTO discounts (product_id, discount) VALUES (?, ?)", (pid, perc))
            conn.commit()

        bot.send_message(message.chat.id, t(user_id, 'discount_saved', percent=perc, product_id=pid))
        if user_id in discount_sessions:
            del discount_sessions[user_id]
    except Exception as e:
        logger.error(f"Ошибка в сохранении скидки: {e}")
        bot.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

# === ОБРАБОТЧИКИ ДЛЯ ADD BOT ===
@botadd.message_handler(commands=['add_product'])
@code_required(bot)
@tariff_required('add_bot')
def add_product1(message):
    try:
        msg = botadd.send_message(message.chat.id, t(message.from_user.id, 'enter_barcode'))
        botadd.register_next_step_handler(msg, process_barcode_step1)
    except Exception as e:
        logger.error(f"Ошибка в команде add_product add_bot: {e}")
        botadd.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def process_barcode_step1(message):
    try:
        user_id = message.from_user.id
        company = get_user_company(user_id)
        if not company:
            botadd.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        product_id = message.text.strip()
        db_name = get_company_db_name(company)
        
        with sqlite3.connect(db_name) as conn:
            cur = conn.cursor()
            cur.execute("SELECT name, quantity FROM products WHERE product_id=?", (product_id,))
            product = cur.fetchone()

        if product:
            name, quantity = product
            msg = botadd.send_message(
                message.chat.id,
                t(user_id, 'product_exists', name=name, product_id=product_id, quantity=quantity)
            )
            botadd.register_next_step_handler(msg, lambda m: update_quantity_step1(m, user_id, product_id, quantity))
        else:
            msg = botadd.send_message(message.chat.id, t(user_id, 'enter_name'))
            botadd.register_next_step_handler(msg, lambda m: process_name_step1(m, user_id, product_id))
    except Exception as e:
        logger.error(f"Ошибка в обработке штрих-кода add_bot: {e}")
        botadd.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def update_quantity_step1(message, user_id, product_id, old_quantity):
    try:
        if "-" in message.text.strip():
            botadd.send_message(message.chat.id, t(user_id, 'no_permission_delete'))
        else:
            try:
                add_qty = int(message.text.strip())
            except ValueError:
                botadd.send_message(message.chat.id, "❌ " + t(user_id, 'enter_number'))
                return

            company = get_user_company(user_id)
            if not company:
                botadd.send_message(message.chat.id, t(user_id, 'company_not_found'))
                return
                
            db_name = get_company_db_name(company)
            with sqlite3.connect(db_name) as conn:
                cur = conn.cursor()
                cur.execute("UPDATE products SET quantity=? WHERE product_id=?", (old_quantity + add_qty, product_id))
                conn.commit()

            botadd.send_message(message.chat.id, t(user_id, 'quantity_updated', old=old_quantity, new=old_quantity + add_qty))
    except Exception as e:
        logger.error(f"Ошибка в обновлении количества add_bot: {e}")
        botadd.send_message(message.chat.id, t(user_id, 'unknown_error'))

def process_name_step1(message, user_id, product_id):
    try:
        name = message.text.strip()
        msg = botadd.send_message(message.chat.id, t(user_id, 'enter_quantity'))
        botadd.register_next_step_handler(msg, lambda m: process_quantity_step1(m, user_id, product_id, name))
    except Exception as e:
        logger.error(f"Ошибка в обработке названия add_bot: {e}")
        botadd.send_message(message.chat.id, t(user_id, 'unknown_error'))

def process_quantity_step1(message, user_id, product_id, name):
    try:
        if "-" in message.text.strip():
            botadd.send_message(message.chat.id, t(user_id, 'no_permission_delete'))
        else:
            try:
                quantity = int(message.text.strip())
            except ValueError:
                botadd.send_message(message.chat.id, "❌ " + t(user_id, 'enter_number'))
                return

            msg = botadd.send_message(message.chat.id, t(user_id, 'enter_price'))
            botadd.register_next_step_handler(msg, lambda m: process_price_step1(m, user_id, product_id, name, quantity))
    except Exception as e:
        logger.error(f"Ошибка в обработке количества add_bot: {e}")
        botadd.send_message(message.chat.id, t(user_id, 'unknown_error'))

def process_price_step1(message, user_id, product_id, name, quantity):
    try:
        try:
            price = int(message.text.strip())
        except ValueError:
            botadd.send_message(message.chat.id, "❌ " + t(user_id, 'enter_number'))
            return

        company = get_user_company(user_id)
        if not company:
            botadd.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)
        with sqlite3.connect(db_name) as conn:
            cur = conn.cursor()
            cur.execute("INSERT INTO products (product_id, name, quantity, price) VALUES (?, ?, ?, ?)", 
                        (product_id, name, quantity, price))
            conn.commit()

        botadd.send_message(message.chat.id, t(user_id, 'product_added', name=name))
    except Exception as e:
        logger.error(f"Ошибка в обработке цены add_bot: {e}")
        botadd.send_message(message.chat.id, t(user_id, 'unknown_error'))

@botadd.message_handler(commands=['increase_product'])
@code_required(bot)
@tariff_required('add_bot')
def increase_product1(message):
    try:
        botadd.send_message(message.chat.id, t(message.from_user.id, 'increase_product'))
        botadd.register_next_step_handler(message, increase_product2)
    except Exception as e:
        logger.error(f"Ошибка в команде increase_product: {e}")
        botadd.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def increase_product2(message):
    try:
        product_id = message.text.strip()
        botadd.send_message(message.chat.id, t(message.from_user.id, 'enter_increase_amount', id=product_id))
        botadd.register_next_step_handler(message, lambda msg: increase_product3(msg, product_id))
    except Exception as e:
        logger.error(f"Ошибка в увеличении товара шаг 2: {e}")
        botadd.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def increase_product3(message, product_id):
    try:
        user_id = message.from_user.id
        if "-" in message.text.strip():
            botadd.send_message(message.chat.id, t(user_id, 'no_permission_delete'))
        else:
            try:
                add_qty = int(message.text.strip())
                company = get_user_company(user_id)
                if not company:
                    botadd.send_message(message.chat.id, t(user_id, 'company_not_found'))
                    return
                    
                db_name = get_company_db_name(company)
                
                with sqlite3.connect(db_name) as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT name, quantity FROM products WHERE product_id = ?", (product_id,))
                    product = cursor.fetchone()

                    if not product:
                        botadd.send_message(message.chat.id, t(user_id, 'product_not_found'))
                        return

                    name, current_qty = product
                    new_qty = current_qty + add_qty

                    cursor.execute("UPDATE products SET quantity = ? WHERE product_id = ?", (new_qty, product_id))
                    conn.commit()

                botadd.send_message(message.chat.id, t(user_id, 'quantity_increased', name=name, quantity=new_qty))

            except Exception as e:
                botadd.send_message(message.chat.id, f"⚠ {t(user_id, 'error')}: {e}")
    except Exception as e:
        logger.error(f"Ошибка в увеличении товара шаг 3: {e}")
        botadd.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

# === ОБРАБОТЧИКИ ДЛЯ SELL BOT ===
@botsell.message_handler(commands=['start_sell'])
@code_required(bot)
@tariff_required('sell_bot')
def start_sell1(message):
    try:
        uid = message.from_user.id
        if current_receipts_sell.get(uid):
            botsell.send_message(message.chat.id, t(uid, 'sale_already'))
        else:
            current_receipts_sell[uid] = []
            current_receipts_meta_sell[uid] = {}
            botsell.send_message(message.chat.id, t(uid, 'sale_started'))
        botsell.register_next_step_handler(message, sell21)
    except Exception as e:
        logger.error(f"Ошибка в команде start_sell sell_bot: {e}")
        botsell.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def sell21(message):
    try:
        uid = message.from_user.id
        text = (message.text or "").strip()
        if text.startswith("/stop"):
            stop_sell1(message)
            return
        if text.startswith("/discount"):
            parts = text.split(maxsplit=1)
            if len(parts) > 1:
                meta = parse_discount_text(parts[1])
                if meta:
                    current_receipts_meta_sell[uid]['discount'] = meta
                    subtotal, disc_val, total_after = calc_totals_for_receipt(current_receipts_sell[uid], meta)
                    botsell.send_message(message.chat.id, t(uid, 'discount_set', value=parts[1], subtotal=subtotal, discount=disc_val, total=total_after))
                else:
                    botsell.send_message(message.chat.id, t(uid, 'discount_error'))
            else:
                botsell.send_message(message.chat.id, t(uid, 'enter_discount'))
                botsell.register_next_step_handler(message, discount_input1)
            botsell.register_next_step_handler(message, sell21)
            return
        sell_product1(message, uid)
    except Exception as e:
        logger.error(f"Ошибка в функции sell21: {e}")
        botsell.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def discount_input1(message):
    try:
        uid = message.from_user.id
        text = (message.text or "").strip()
        meta = parse_discount_text(text)
        if not meta:
            botsell.send_message(message.chat.id, t(uid, 'discount_error'))
        else:
            current_receipts_meta_sell[uid]['discount'] = meta
            subtotal, disc_val, total_after = calc_totals_for_receipt(current_receipts_sell[uid], meta)
            botsell.send_message(
            message.chat.id,
            t(uid, 'discount_set', value=text, subtotal=subtotal, discount=disc_val, total=total_after)
        )
            botsell.register_next_step_handler(message, sell21)
    except Exception as e:
        logger.error(f"Ошибка в обработке скидки sell_bot: {e}")
        botsell.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def sell_product1(message, uid):
    try:
        product_id = (message.text or "").strip()
        company = get_user_company(uid)
        
        if not company:
            botsell.send_message(message.chat.id, t(uid, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)
        
        try:
            with sqlite3.connect(db_name) as conn:
                c = conn.cursor()
                c.execute("SELECT id, name, quantity, price FROM products WHERE product_id=?", (product_id,))
                products = c.fetchall()

            if not products:
                botsell.send_message(message.chat.id, t(uid, 'product_not_found'))
            elif len(products) == 1:
                db_id, pname, qty, price = products[0]
                clean_price = int(str(price).replace(" ", ""))
                final_price, dperc = get_discounted_price(uid, product_id, clean_price)

                if qty > 1:
                    with sqlite3.connect(db_name) as conn:
                        conn.execute("UPDATE products SET quantity=quantity-1 WHERE id=?", (db_id,))
                else:
                    with sqlite3.connect(db_name) as conn:
                        conn.execute("DELETE FROM products WHERE id=?", (db_id,))
                
                discount_text = f"(-{dperc}%)" if dperc else ""
                botsell.send_message(message.chat.id, t(uid, 'product_sold', name=pname, price=final_price, discount=discount_text))

                current_receipts_sell[uid].append({
                    'name': pname,
                    'base_price': clean_price,
                    'final_price': final_price,
                    'discount': dperc
                })
            else:
                markup = InlineKeyboardMarkup()
                for db_id, pname, qty, price in products:
                    markup.add(InlineKeyboardButton(
                        text=f"{pname} ({qty} шт.)",
                        callback_data=f"sell_{uid}_{db_id}"
                    ))
                botsell.send_message(message.chat.id, t(uid, 'multiple_products'), reply_markup=markup)

        except Exception as e:
            botsell.send_message(message.chat.id, f"⚠ {t(uid, 'error')}: {e}")
        botsell.register_next_step_handler(message, sell21)
    except Exception as e:
        logger.error(f"Ошибка в продаже товара sell_bot: {e}")
        botsell.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

@botsell.message_handler(commands=['stop'])
@code_required(bot)
def stop_command1(message):
    try:
        stop_sell1(message)
    except Exception as e:
        logger.error(f"Ошибка в команде stop sell_bot: {e}")
        botsell.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def stop_sell1(message):
    try:
        uid = message.from_user.id
        rlist = current_receipts_sell.get(uid, [])
        if not rlist:
            botsell.send_message(message.chat.id, t(uid, 'empty_receipt'))
            return

        discount_meta = current_receipts_meta_sell.get(uid, {}).get('discount')
        subtotal, disc_val, total_after = calc_totals_for_receipt(rlist, discount_meta)
        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        dtext = ""
        if discount_meta:
            if discount_meta[0] == 'percent':
                dtext = f"{discount_meta[1]}%"
            else:
                dtext = str(discount_meta[1])

        company = get_user_company(uid)
        if not company:
            botsell.send_message(message.chat.id, t(uid, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)

        with sqlite3.connect(db_name) as conn:
            c = conn.cursor()
            c.execute("INSERT INTO receipts (date,total,discount,items) VALUES (?,?,?,?)",
                      (date_str,total_after,dtext,str(rlist)))
            conn.commit()
            rid = c.lastrowid

        # Генерируем PDF чек
        pdf_path = generate_receipt_pdf(uid, rid, rlist, discount_meta)
        
        if pdf_path:
            with open(pdf_path, "rb") as f:
                botsell.send_document(message.chat.id, f)
            try:
                os.remove(pdf_path)
            except:
                pass
        else:
            botsell.send_message(message.chat.id, t(uid, 'receipt_created', id=rid, total=total_after))

        if uid in current_receipts_sell:
            del current_receipts_sell[uid]
        if uid in current_receipts_meta_sell:
            del current_receipts_meta_sell[uid]
    except Exception as e:
        logger.error(f"Ошибка в остановке продажи sell_bot: {e}")
        botsell.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

# === ОБРАБОТЧИКИ ДЛЯ ПОИСКОВЫХ БОТОВ ===
# === ОБРАБОТЧИКИ ДЛЯ ПОИСКА ПО ШТРИХ-КОДУ (BOTSWB) ===
@botswb.message_handler(commands=['start', 'search'])
@code_required(bot)
@tariff_required('search_barcode')
def barcode_search_start(message):
    try:
        botswb.send_message(message.chat.id, t(message.from_user.id, 'search_barcode'))
        botswb.register_next_step_handler(message, barcode_search_process)
    except Exception as e:
        logger.error(f"Ошибка в команде start/search botswb: {e}")
        botswb.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def barcode_search_process(message):
    try:
        user_id = message.from_user.id
        product_id = message.text.strip()
        
        if product_id.lower() in ['/start', '/search', '/stop']:
            return
            
        company = get_user_company(user_id)
        
        if not company:
            botswb.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)
        
        with sqlite3.connect(db_name) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM products WHERE product_id = ?", (product_id,))
            product = cursor.fetchone()

        if product:
            db_id, product_code, name, quantity, price = product
            response = t(user_id, 'product_found', name=name, code=product_code, price=price, quantity=quantity)
            
            # Добавляем информацию о скидке если есть
            cursor.execute("SELECT discount FROM discounts WHERE product_id = ?", (product_id,))
            discount_row = cursor.fetchone()
            if discount_row:
                response += f"\n🎯 Скидка: {discount_row[0]}%"
                
            botswb.send_message(message.chat.id, response)
        else:
            botswb.send_message(message.chat.id, t(user_id, 'product_not_found_barcode'))
        
        # Предлагаем новый поиск
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("🔍 " + t(user_id, 'new_search'), callback_data="new_search_barcode"))
        botswb.send_message(message.chat.id, t(user_id, 'want_new_search'), reply_markup=markup)
    except Exception as e:
        logger.error(f"Ошибка в поиске по штрих-коду botswb: {e}")
        botswb.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

@botswb.callback_query_handler(func=lambda call: call.data == 'new_search_barcode')
def new_barcode_search(call):
    try:
        user_id = call.from_user.id
        # Удаляем сообщение с кнопками
        delete_message_after_callback(botswb, call)
        botswb.send_message(call.message.chat.id, t(user_id, 'search_barcode'))
        botswb.register_next_step_handler(call.message, barcode_search_process)
        botswb.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в новом поиске по штрих-коду: {e}")
        try:
            botswb.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

# === ОБРАБОТЧИКИ ДЛЯ ПОИСКА ПО ИМЕНИ (BOTSWN) ===
@botswn.message_handler(commands=['start', 'search'])
@code_required(bot)
@tariff_required('search_name')
def name_search_start(message):
    try:
        botswn.send_message(message.chat.id, t(message.from_user.id, 'search_name'))
        botswn.register_next_step_handler(message, name_search_process)
    except Exception as e:
        logger.error(f"Ошибка в команде start/search botswn: {e}")
        botswn.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

def name_search_process(message):
    try:
        user_id = message.from_user.id
        product_name = message.text.strip()
        
        if product_name.lower() in ['/start', '/search', '/stop']:
            return
            
        company = get_user_company(user_id)
        
        if not company:
            botswn.send_message(message.chat.id, t(user_id, 'company_not_found'))
            return
            
        db_name = get_company_db_name(company)
        
        with sqlite3.connect(db_name) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM products WHERE name LIKE ?", ('%' + product_name + '%',))
            products = cursor.fetchall()

        if products:
            result = t(user_id, 'products_found')
            for db_id, product_code, name, quantity, price in products:
                # Проверяем скидку для каждого товара
                cursor.execute("SELECT discount FROM discounts WHERE product_id = ?", (product_code,))
                discount_row = cursor.fetchone()
                discount_text = f" (скидка: {discount_row[0]}%)" if discount_row else ""
                
                result += t(user_id, 'product_item', name=name, code=product_code, price=price, quantity=quantity)
                result = result.replace("\n\n", f"{discount_text}\n\n")
            
            # Если много результатов, разбиваем на несколько сообщений
            if len(result) > 4000:
                parts = [result[i:i+4000] for i in range(0, len(result), 4000)]
                for part in parts:
                    botswn.send_message(message.chat.id, part)
            else:
                botswn.send_message(message.chat.id, result)
        else:
            botswn.send_message(message.chat.id, t(user_id, 'product_not_found_name'))
        
        # Предлагаем новый поиск
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("🔍 " + t(user_id, 'new_search'), callback_data="new_search_name"))
        botswn.send_message(message.chat.id, t(user_id, 'want_new_search'), reply_markup=markup)
    except Exception as e:
        logger.error(f"Ошибка в поиске по имени botswn: {e}")
        botswn.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

@botswn.callback_query_handler(func=lambda call: call.data == 'new_search_name')
def new_name_search(call):
    try:
        user_id = call.from_user.id
        # Удаляем сообщение с кнопками
        delete_message_after_callback(botswn, call)
        botswn.send_message(call.message.chat.id, t(user_id, 'search_name'))
        botswn.register_next_step_handler(call.message, name_search_process)
        botswn.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в новом поиске по имени: {e}")
        try:
            botswn.answer_callback_query(call.id, t(call.from_user.id, 'unknown_error'))
        except:
            pass

@botswb.message_handler(commands=['help'])
@code_required(bot)
def help_barcode_bot(message):
    try:
        user_id = message.from_user.id
        botswb.send_message(message.chat.id, t(user_id, 'help_barcode_bot'), parse_mode='Markdown')
    except Exception as e:
        logger.error(f"Ошибка в команде help botswb: {e}")
        botswb.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

@botswn.message_handler(commands=['help'])
@code_required(bot)
def help_name_bot(message):
    try:
        user_id = message.from_user.id
        botswn.send_message(message.chat.id, t(user_id, 'help_name_bot'), parse_mode='Markdown')
    except Exception as e:
        logger.error(f"Ошибка в команде help botswn: {e}")
        botswn.send_message(message.chat.id, t(message.from_user.id, 'unknown_error'))

# === НАСТРОЙКА ШРИФТОВ ===
FONTS_DIR = os.path.join(BASE_DIR, 'fonts')
FONT_REGULAR_PATH = os.path.join(FONTS_DIR, 'NotoSans-Regular.ttf')
FONT_BOLD_PATH = os.path.join(FONTS_DIR, 'NotoSans-Bold.ttf')

# Создаем папку для шрифтов если ее нет
os.makedirs(FONTS_DIR, exist_ok=True)

# Функция скачивания шрифтов с поддержкой кириллицы
def download_fonts():
    """Скачиваем шрифты Noto Sans если их нет в папке"""
    try:
        fonts_to_download = {
            'NotoSans-Regular.ttf': 'https://github.com/googlefonts/noto-fonts/raw/main/hinted/ttf/NotoSans/NotoSans-Regular.ttf',
            'NotoSans-Bold.ttf': 'https://github.com/googlefonts/noto-fonts/raw/main/hinted/ttf/NotoSans/NotoSans-Bold.ttf'
        }
        
        for font_name, font_url in fonts_to_download.items():
            font_path = os.path.join(FONTS_DIR, font_name)
            if not os.path.exists(font_path):
                print(f"Скачиваем {font_name}...")
                response = requests.get(font_url, timeout=60)
                response.raise_for_status()
                
                # Проверяем, что это действительно шрифт
                if len(response.content) < 10000:  # Шрифты обычно больше 10KB
                    print(f"Ошибка: файл слишком маленький для шрифта {font_name}")
                    continue
                    
                with open(font_path, 'wb') as f:
                    f.write(response.content)
                print(f"{font_name} скачан успешно! Размер: {len(response.content)} байт")
    except Exception as e:
        print(f"Ошибка скачивания шрифтов: {e}")

# Функция регистрации шрифтов
def register_fonts():
    """Регистрируем шрифты для использования в PDF"""
    try:
        # Пробуем зарегистрировать Noto Sans
        if os.path.exists(FONT_REGULAR_PATH) and os.path.exists(FONT_BOLD_PATH):
            try:
                # Проверяем размер файлов
                if (os.path.getsize(FONT_REGULAR_PATH) > 100000 and 
                    os.path.getsize(FONT_BOLD_PATH) > 100000):
                    
                    pdfmetrics.registerFont(TTFont('NotoSans', FONT_REGULAR_PATH))
                    pdfmetrics.registerFont(TTFont('NotoSans-Bold', FONT_BOLD_PATH))
                    print("Шрифты Noto Sans успешно зарегистрированы")
                    return 'NotoSans'
                else:
                    print("Файлы шрифтов слишком маленькие")
            except Exception as e:
                print(f"Ошибка регистрации шрифтов Noto Sans: {e}")
        
        # Пробуем использовать системный Arial
        try:
            arial_paths = [
                'C:/Windows/Fonts/arial.ttf',
                'C:/Windows/Fonts/arialbd.ttf',
                '/usr/share/fonts/truetype/msttcorefonts/arial.ttf'
            ]
            
            for font_path in arial_paths:
                if os.path.exists(font_path):
                    try:
                        pdfmetrics.registerFont(TTFont('Arial', font_path))
                        pdfmetrics.registerFont(TTFont('Arial-Bold', font_path.replace('.ttf', 'bd.ttf')))
                        print("Системный шрифт Arial зарегистрирован")
                        return 'Arial'
                    except:
                        continue
        except Exception as e:
            print(f"Ошибка регистрации системных шрифтов: {e}")
            
        print("Используем стандартные шрифты - кириллица может не отображаться")
        return 'Helvetica'
            
    except Exception as e:
        print(f"Ошибка регистрации шрифтов: {e}")
        return 'Helvetica'

# Функция проверки поддержки кириллицы
def check_cyrillic_support():
    """Проверяем, поддерживает ли текущий шрифт кириллицу"""
    try:
        # Создаем временный PDF для проверки
        c = canvas.Canvas(os.path.join(FONTS_DIR, 'test.pdf'))
        c.setFont(f"{font_family}", 12)
        c.drawString(10, 10, "Тест кириллицы: абвгд")
        c.save()
        
        # Если не было исключения, считаем что поддерживает
        return True
    except Exception as e:
        print(f"Шрифт {font_family} не поддерживает кириллицу: {e}")
        return False

# Загрузка и регистрация шрифтов
download_fonts()
font_family = register_fonts()

# Проверяем поддержку кириллицы
cyrillic_supported = check_cyrillic_support()
if not cyrillic_supported and font_family != 'Helvetica':
    print("Переключаемся на стандартные шрифты из-за проблем с кириллицей")
    font_family = 'Helvetica'

print(f"Используемый шрифт: {font_family}, поддержка кириллицы: {cyrillic_supported}")

# === ОБНОВЛЕННАЯ ФУНКЦИЯ ГЕНЕРАЦИИ ЧЕКА ===
def generate_receipt_pdf(user_id, receipt_id, receipt_data, discount_meta=None):
    """Генерация PDF чека с поддержкой кириллицы"""
    try:
        path = f"receipt_{receipt_id}.pdf"
        
        # Рассчитываем динамическую высоту
        base_height = 120 * mm
        item_height = 15 * mm
        total_items_height = len(receipt_data) * item_height
        page_height = base_height + total_items_height
        page_width = 80 * mm
        
        c = canvas.Canvas(path, pagesize=(page_width, page_height))
        width, height = page_width, page_height
        y = height - 10 * mm

        # Шапка с логотипом
        logo_path = save_logo_to_file(user_id)
        if logo_path and os.path.exists(logo_path):
            try:
                logo_width = 30 * mm
                logo_height = 15 * mm
                c.drawImage(logo_path, width/2 - logo_width/2, y - logo_height, 
                           logo_width, logo_height, preserveAspectRatio=True)
                y -= logo_height + 5 * mm
            except Exception as e:
                print(f"Ошибка отображения логотипа: {e}")
                c.setFont(f"{font_family}-Bold", 12)
                c.drawCentredString(width/2, y - 10*mm, "🛒 МАГАЗИН")
                y -= 20 * mm
        else:
            c.setFont(f"{font_family}-Bold", 12)
            c.drawCentredString(width/2, y - 5*mm, "🛒 МАГАЗИН")
            y -= 15 * mm
        
        # Информация о чеке
        c.setFont(font_family, 9)
        c.drawCentredString(width/2, y, "Кассовый чек")
        y -= 6*mm
        
        c.setFont(font_family, 8)
        c.drawString(10*mm, y, f"Чек №: {receipt_id}")
        y -= 5*mm
        c.drawString(10*mm, y, f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}")
        y -= 6*mm
        
        c.line(10*mm, y, width-10*mm, y)
        y -= 10*mm

        # Список товаров
        for item in receipt_data:
            name = item['name']
            price_per_item = item['base_price']
            final_price = item['final_price']
            discount = item.get('discount', 0)
            quantity = item.get('quantity', 1)

            # Название товара
            c.setFont(f"{font_family}-Bold", 9)
            if len(name) > 25:
                display_name = name[:25] + "..."
            else:
                display_name = name
            c.drawString(10*mm, y, display_name)
            y -= 4*mm

            # Детали товара
            c.setFont(font_family, 8)
            if quantity > 1:
                details = f"{quantity} шт × {price_per_item:,} = {final_price * quantity:,} сум"
            else:
                details = f"1 шт × {price_per_item:,} = {final_price:,} сум"
            
            c.drawString(12*mm, y, details)
            y -= 4*mm

            # Скидка
            if discount:
                c.setFont(font_family, 7)
                discount_text = f"Скидка: -{discount}%"
                c.drawString(12*mm, y, discount_text)
                y -= 4*mm

            y -= 4*mm

        # Итоговая линия
        c.line(10*mm, y, width-10*mm, y)
        y -= 8*mm

        # Итоги
        subtotal, disc_val, total_after = calc_totals_for_receipt(receipt_data, discount_meta)

        c.setFont(font_family, 9)
        c.drawString(10*mm, y, "Подитог:")
        c.drawRightString(width-10*mm, y, f"{subtotal:,} сум")
        y -= 6*mm

        if disc_val > 0:
            c.drawString(10*mm, y, "Скидка:")
            c.drawRightString(width-10*mm, y, f"-{disc_val:,} сум")  # Исправлено здесь
            y -= 6*mm

        c.setFont(f"{font_family}-Bold", 11)
        c.drawString(10*mm, y, "ИТОГО:")
        c.drawRightString(width-10*mm, y, f"{total_after:,} сум")
        y -= 12*mm

        # Подвал
        c.setFont(font_family, 8)
        c.drawCentredString(width/2, y, "Спасибо за покупку!")
        y -= 5*mm
        c.drawCentredString(width/2, y, "Возврат в течение 10 дней")

        c.save()
        return path
        
    except Exception as e:
        logger.error(f"Ошибка генерации чека: {e}")
        
        # Fallback: создаем простой текстовый чек
        try:
            text_path = f"receipt_{receipt_id}.txt"
            with open(text_path, 'w', encoding='utf-8') as f:
                f.write(f"Чек №: {receipt_id}\n")
                f.write(f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}\n")
                f.write("="*40 + "\n")
                
                for item in receipt_data:
                    name = item['name']
                    price = item['final_price']
                    quantity = item.get('quantity', 1)
                    f.write(f"{name} - {quantity} шт × {price:,} сум\n")
                
                f.write("="*40 + "\n")
                subtotal, disc_val, total_after = calc_totals_for_receipt(receipt_data, discount_meta)
                f.write(f"Подитог: {subtotal:,} сум\n")
                if disc_val > 0:
                    f.write(f"Скидка: -{disc_val:,} сум\n")  # И здесь тоже исправлено
                f.write(f"ИТОГО: {total_after:,} сум\n")
            
            return text_path
        except:
            return None
        
# === ОБРАБОТЧИКИ КНОПОК МЕНЮ ===
@bot.message_handler(func=lambda m: m.text in [
    TEXTS_MENU['ru']['btn_start_sell'], TEXTS_MENU['uz']['btn_start_sell'],
    TEXTS_MENU['ru']['btn_add_product'], TEXTS_MENU['uz']['btn_add_product'],
    TEXTS_MENU['ru']['btn_set_discount'], TEXTS_MENU['uz']['btn_set_discount'],
    TEXTS_MENU['ru']['btn_search_name'], TEXTS_MENU['uz']['btn_search_name'],
    TEXTS_MENU['ru']['btn_search_barcode'], TEXTS_MENU['uz']['btn_search_barcode'],
    TEXTS_MENU['ru']['btn_receipts'], TEXTS_MENU['uz']['btn_receipts'],
    TEXTS_MENU['ru']['btn_settings'], TEXTS_MENU['uz']['btn_settings'],
    TEXTS_MENU['ru']['btn_back'], TEXTS_MENU['uz']['btn_back'],
    TEXTS_MENU['ru']['btn_logout'], TEXTS_MENU['uz']['btn_logout'],
    TEXTS_MENU['ru']['btn_pay_tariff'], TEXTS_MENU['uz']['btn_pay_tariff'],
    TEXTS_MENU['ru']['btn_change_tariff'], TEXTS_MENU['uz']['btn_change_tariff'],
    TEXTS_MENU['ru']['btn_my_tariff'], TEXTS_MENU['uz']['btn_my_tariff'],
    TEXTS_MENU['ru']['btn_change_logo'], TEXTS_MENU['uz']['btn_change_logo'],
    TEXTS_MENU['ru']['btn_change_lang'], TEXTS_MENU['uz']['btn_change_lang'],
    TEXTS_MENU['ru']['btn_payment_history'], TEXTS_MENU['uz']['btn_payment_history']
])
def handle_menu_buttons(message):
    try:
        user_id = str(message.from_user.id)
        lang = get_user_language(user_id)
        if lang not in ['ru', 'uz']:
            lang = 'ru'
        t = TEXTS_MENU[lang]

        def run_command(cmd):
            fake_msg = message
            fake_msg.text = cmd
            bot.process_new_messages([fake_msg])

        # === Главное меню ===
        if message.text in [t['btn_start_sell'], TEXTS_MENU['uz']['btn_start_sell']]:
            run_command('/start_sell'); return

        if message.text in [t['btn_add_product'], TEXTS_MENU['uz']['btn_add_product']]:
            run_command('/add_product'); return

        if message.text in [t['btn_set_discount'], TEXTS_MENU['uz']['btn_set_discount']]:
            run_command('/discount_item'); return

        if message.text in [t['btn_search_name'], TEXTS_MENU['uz']['btn_search_name']]:
            run_command('/search_with_name'); return

        if message.text in [t['btn_search_barcode'], TEXTS_MENU['uz']['btn_search_barcode']]:
            run_command('/search_with_barcode'); return

        if message.text in [t['btn_receipts'], TEXTS_MENU['uz']['btn_receipts']]:
            run_command('/receipts'); return

        # === Настройки ===
        if message.text in [t['btn_settings'], TEXTS_MENU['uz']['btn_settings']]:
            bot.send_message(message.chat.id, t['settings_title'], reply_markup=settings_menu_markup(lang))
            return

        if message.text in [t['btn_back'], TEXTS_MENU['uz']['btn_back']]:
            bot.send_message(message.chat.id, t['menu_main_title'], reply_markup=main_menu_markup(lang))
            return

        if message.text in [t['btn_pay_tariff'], TEXTS_MENU['uz']['btn_pay_tariff']]:
            run_command('/pay'); return
        
        if message.text in [t['btn_logout'], TEXTS_MENU['uz']['btn_logout']]:
            run_command('/logout'); return
        
        if message.text in [t['btn_change_tariff'], TEXTS_MENU['uz']['btn_change_tariff']]:
            run_command('/change_tariff'); return

        if message.text in [t['btn_my_tariff'], TEXTS_MENU['uz']['btn_my_tariff']]:
            run_command('/mytariff'); return

        if message.text in [t['btn_change_logo'], TEXTS_MENU['uz']['btn_change_logo']]:
            run_command('/set_logo'); return

        if message.text in [t['btn_change_lang'], TEXTS_MENU['uz']['btn_change_lang']]:
            run_command('/language'); return

        if message.text in [t['btn_payment_history'], TEXTS_MENU['uz']['btn_payment_history']]:
            run_command('/payment_history'); return

    except Exception as e:
        print(f"[handle_menu_buttons] Ошибка: {e}")



# === ОБРАБОТЧИК НЕПОНЯТНЫХ СООБЩЕНИЙ (с фильтром) ===
@bot.message_handler(
    func=lambda m: (
        hasattr(m, 'text')
        and m.text
        and not m.text.startswith('/')
        and m.text not in sum([list(TEXTS_MENU[lang].values()) for lang in ['ru', 'uz']], [])
    ),
    content_types=['text', 'photo', 'video', 'document', 'sticker']
)
def handle_unknown(message):
    try:
        user_id = str(message.from_user.id)
        lang = get_user_language(user_id) or 'ru'

        # если текст отсутствует (например, фото или стикер)
        if not getattr(message, 'text', None):
            text = (
                "⚠️ Отправьте, пожалуйста, текстовое сообщение."
                if lang == 'ru'
                else "⚠️ Iltimos, matnli xabar yuboring."
            )
        else:
            text = (
                "❓ Я не понял ваш запрос."
                if lang == 'ru'
                else "❓ So‘rovingizni tushunmadim."
            )

        bot.send_message(message.chat.id, text, reply_markup=main_menu_markup(lang))

    except Exception as e:
        print(f"[handle_unknown] Ошибка: {e}")


# === ЗАПУСК БОТОВ ===
def run_bot_safe(bot_instance, bot_name):
    """Безопасный запуск бота с обработкой исключений"""
    while True:
        try:
            logger.info(f"Запуск {bot_name}...")
            bot_instance.infinity_polling(timeout=30, long_polling_timeout=30)
        except Exception as e:
            logger.error(f"Ошибка в {bot_name}: {str(e)}")
            logger.info(f"Перезапуск {bot_name} через 10 секунд...")
            time.sleep(10)

# Добавьте эту функцию в начало, перед запуском ботов
def check_fonts():
    """Проверка и загрузка шрифтов при запуске"""
    print("Проверка шрифтов...")
    download_fonts()
    global font_family
    font_family = register_fonts()
    
    # Принудительно используем Arial если он доступен
    try:
        arial_path = 'C:/Windows/Fonts/arial.ttf'
        if os.path.exists(arial_path):
            pdfmetrics.registerFont(TTFont('Arial', arial_path))
            pdfmetrics.registerFont(TTFont('Arial-Bold', 'C:/Windows/Fonts/arialbd.ttf'))
            font_family = 'Arial'
            print("Принудительно используем системный Arial")
    except:
        pass
        
    print(f"Используемый шрифт: {font_family}")

# В основном блоке:
if __name__ == "__main__":
    flask_thread = threading.Thread(
    target=lambda: app.run(host="0.0.0.0", port=10000),
    daemon=True
    )
    flask_thread.start()
    logger.info("=" * 50)
    logger.info("ЗАПУСК МНОГОПОЛЬЗОВАТЕЛЬСКОЙ ERP СИСТЕМЫ")
    logger.info("=" * 50)
    
    # Проверяем и загружаем шрифты
    check_fonts()
    
    # Инициализация базы данных
    ensure_user_tables()
    
    # Запускаем проверку подписок в отдельном потоке
    subscription_thread = threading.Thread(target=run_subscription_check, daemon=True)
    subscription_thread.start()
    
    # Запускаем всех ботов
    bot_threads = []
    
    for bot_instance, bot_name in [
        (bot, "Main Bot"),
        (botadd, "Add Bot"), 
        (botsell, "Sell Bot"),
        (botswb, "Search Barcode Bot"),
        (botswn, "Search Name Bot")
    ]:
        thread = threading.Thread(
            target=run_bot_safe,
            args=(bot_instance, bot_name),
            daemon=True
        )
        thread.start()
        bot_threads.append(thread)
        time.sleep(2)  # Пауза между запуском ботов
    
    # Основной цикл
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Остановка системы...")

# (доп.) Функция автоочистки устаревших pending_requests
def cleanup_pending_requests():
    """Удаляет заявки старше 24 часов"""
    try:
        now = datetime.now()
        expired = []
        for user_id, data in list(pending_requests.items()):
            ra = data.get('requested_at')
            if not ra:
                expired.append(user_id)
                continue
            try:
                requested_at = datetime.fromisoformat(ra)
                if now - requested_at > timedelta(hours=24):
                    expired.append(user_id)
            except Exception:
                expired.append(user_id)
        for uid in expired:
            pending_requests.pop(uid, None)
        if expired:
            logger.info(f"Очищено {len(expired)} устаревших pending_requests")
    except Exception as e:
        logger.error(f"Ошибка очистки pending_requests: {e}")

def start_cleanup_thread():
    def loop():
        while True:
            cleanup_pending_requests()
            time.sleep(86400)
    threading.Thread(target=loop, daemon=True).start()

# Запускаем поток очистки заявок
start_cleanup_thread()
