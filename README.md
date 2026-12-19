# Олонхо — страница о якутском героическом эпосе

Личная страница об олонхо: три мира, богатыри айыы, чудовища абааһы, сказители-олонхосуты и признание ЮНЕСКО.

Сайт работает на GitHub Pages:

- Русский: https://iindev-solutions.github.io/olonkho-sakha-page/
- English: https://iindev-solutions.github.io/olonkho-sakha-page/en/
- Саха (латиница Новгородова): https://iindev-solutions.github.io/olonkho-sakha-page/sah/

## Языки

Русский язык — исходный. `index.html` — русская страница. Скрипт `tools/build_i18n.py` собирает из неё `en/index.html` и `sah/index.html`.

Строки перевода лежат в `i18n/text.en.json` и `i18n/text.sah.json`. Заголовки и описания лежат в `i18n/meta.json`. Тексты трёх миров для переключателя сигилов лежат в `i18n/runtime.json`.

Якутский текст хранится в кириллице. При сборке скрипт переводит его в латиницу Новгородова. Правила лежат в `i18n/novgorodov.py`. Основа правил — проект [sakha-novgorodov](https://github.com/s4m5apu3l/sakha-novgorodov). Якутская страница получает `lang="sah-Latn"`. Особые знаки (ŋ ɔ ɕ ɟ ɯ ɲ ʃ ʎ ʒ ʦ) рисует шрифт Noto Sans Sakha.

Английский и якутский переводы сделаны машинно через Google Translate (ru → sah). Им нужна проверка носителем языка.

## Иллюстрации

Вся графика — точечные растровые изображения. Скрипт `tools/build_art.py` берёт четыре рисунка из `source/` (`img-2.jpg` — `img-5.jpg`). Скрипт удаляет фон, переводит тон в сетку точек и сохраняет WebP в `public/art/`. Сигил и дерево миров строятся математически.

Готовые файлы лежат в репозитории. Пересборка нужна только после правки рисунков:

```
npm run art
```

Для пересборки нужны Python-пакеты `pillow`, `numpy`, `opencv-python` и `rembg`.

## Стек

- Vite 7 и чистые HTML, CSS и JavaScript, без фреймворка.
- Шрифты Onest, JetBrains Mono и Noto Sans Sakha лежат локально в `public/fonts/`.
- `base: "./"` в `vite.config.js`: сборка работает и в корне домена, и в подпапке.
- Vite собирает три страницы: `index.html`, `en/index.html` и `sah/index.html`.

## Запуск

Нужны Node.js 20.19+ и Python 3.10+.

```
npm install
npm run dev
```

Откройте http://127.0.0.1:5179/.

| Команда | Что делает |
| --- | --- |
| `npm run i18n` | Собирает `en/index.html` и `sah/index.html`. |
| `npm run dev` | Собирает страницы `en` и `sah` и запускает Vite на порту 5179. |
| `npm run build` | Собирает страницы `en` и `sah` и кладёт готовый сайт в `dist/`. |
| `npm run preview` | Показывает `dist/` на порту 5179. |
| `npm run deploy` | Собирает сайт и публикует `dist/` в ветку `gh-pages`. |
| `npm run verify` | Проверяет сайт в Chrome через Playwright. |
| `npm run art` | Пересобирает точечные иллюстрации. |

## Проверка

`tools/verify.py` открывает все три языка в Chrome через Playwright. Нужны Python-пакет `playwright` и Chrome. Путь к Chrome можно задать переменной `CHROME_PATH`.

Перед запуском откройте `npm run dev` в другом окне. Скрипт проверяет dev-сервер на `http://127.0.0.1:5179/`. Флаг `--dist` поднимает временный сервер над `dist/`.

Скрипт проверяет:

- `html lang`, `title`, canonical, hreflang и `og:url`;
- переключатель языков и `aria-current`;
- загрузку шрифтов и картинок;
- отсутствие горизонтальной прокрутки на ширине 360, 390, 768, 1024, 1440 и 1920 px;
- переключатель сигилов и вкладки миров (мышь, касание, клавиатура);
- skip-link, reduced-motion и ошибки консоли.

Скриншоты сохраняются в `work/shots/`.

## Структура

```
i18n/
  meta.json        заголовки и описания для en и sah
  novgorodov.py    кириллица → латиница Новгородова
  runtime.json     тексты трёх миров для JavaScript
  text.en.json     английские строки
  text.sah.json    якутские строки в кириллице
public/
  art/             точечные WebP-иллюстрации
  fonts/           Onest, JetBrains Mono, Noto Sans Sakha и тексты OFL
  favicon.svg
source/            исходные рисунки (img-2.jpg — img-5.jpg)
src/
  main.js          сигилы, вкладки миров, волна, появление блоков
  styles.css       стили
tools/
  build_art.py     точечные иллюстрации
  build_i18n.py    сборка en/index.html и sah/index.html
  publish_pages.py публикация dist/ в ветку gh-pages
  verify.py        браузерная проверка
index.html         русская страница (исходник)
package.json
vite.config.js
```

Каталоги `en/`, `sah/`, `dist/` и `work/` создаются при сборке и проверке. Они не входят в репозиторий.

## Деплой

GitHub Pages отдаёт ветку `gh-pages`. Команда `npm run deploy` собирает `dist/` и публикует его в эту ветку.

## Шрифты и права

- Onest, JetBrains Mono и Noto Sans Sakha распространяются по лицензии SIL Open Font License. Тексты лицензий лежат в `public/fonts/OFL-*.txt`.
- Рисунки в `source/` и иллюстрации в `public/art/` — личные работы автора. Не используйте их без разрешения.
