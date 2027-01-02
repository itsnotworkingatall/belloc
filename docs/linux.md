# Лаўнчар на Linux

Лаўнчар (`launcher/app.py`) працуе і на Linux: шукае гульні Steam, ставіць, абнаўляе і
выдаляе пераклады, як на Windows. Exe-файлаў для Linux няма — лаўнчар запускаецца з
зыходнікаў: на NixOS праз flake, на іншых дыстрыбутывах — праз Python.

Са Steam і гульнёй праверана на NixOS (Steam з nixpkgs, Frostpunk праз Proton). Іншыя
дыстрыбутывы правяраюцца аўтаматычна, у CI на кожную змену кода: гл. [Тэсты](#тэсты).

## NixOS

Flake (`flake.nix`) у корані рэпазіторыя: пакет (`nix/package.nix`) і модуль NixOS
(`nix/module.nix`). У `flake.nix` сістэмы:

```nix
inputs.belloc = {
  url = "github:stopthatnoise/belloc";
  inputs.nixpkgs.follows = "nixpkgs";
};

# у nixosSystem { modules = [ … ]; }
inputs.belloc.nixosModules.default
```

і ў канфігурацыі:

```nix
programs.belloc.enable = true;
```

| опцыя | што робіць |
|---|---|
| `programs.belloc.enable` | ставіць лаўнчар: каманда `belloc` і ярлык «belloc» у меню (раздзел «Гульні») |
| `programs.belloc.package` | які пакет ставіць; па змаўчанні — belloc, сабраны з nixpkgs самой сістэмы (тыя ж Python і Qt) |

Калі `programs.steam.enable` не ўключаны, модуль папярэджвае пры зборцы: лаўнчар шукае
гульні ў бібліятэках Steam (папку гульні можна пазначыць і ўручную). Без модуля пакет
можна паставіць і напрамую — `inputs.belloc.packages.${pkgs.stdenv.hostPlatform.system}.default`
у `environment.systemPackages` або `home.packages`.

Лаўнчар запускаецца па-за FHS-асяроддзем Steam: яму трэба толькі чытаць і пісаць
файлы ў бібліятэцы Steam, а гульні ён запускае праз `steam://`.

Пакет пакуль ставіць пераклады Frostpunk, Control Resonant і 007 First Light. Для
Clair Obscur: Expedition 33 і Indiana Jones патрэбны `pyooz`, для Silver Pines,
Probably Stolen, Pony Island, How to Fish і BATTLETECH — `UnityPy`. У пакеце іх няма,
таму ўсталёўка перакладу гэтых гульняў скончыцца памылкай.

Каманда `belloc --selftest /tmp/st` запісвае вынік у `/tmp/st.txt`. Код выхаду 1
чаканы, калі ўсе радкі з `ПАМЫЛКА` паведамляюць толькі пра адсутнасць неабавязковых
модуляў (`UnityPy`, `cv2`, `ooz`, `PIL`, `fontTools`, `etcpak`, `texture2ddecoder`).
Іншыя памылкі патрабуюць праверкі.

## Іншыя дыстрыбутывы

Патрэбны Python 3.12 або навейшы, git і сістэмныя бібліятэкі Qt:

| дыстрыбутыў | пакеты |
|---|---|
| Ubuntu 24.04+, Debian 13+ | `sudo apt install git python3-venv libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3 libglib2.0-0t64` |
| Fedora | `sudo dnf install git python3 mesa-libEGL mesa-libGL libxkbcommon fontconfig dbus-libs glib2` |
| Arch | `sudo pacman -S git python mesa libxkbcommon fontconfig dbus glib2` |
| openSUSE Tumbleweed | `sudo zypper in git python3 Mesa-libEGL1 Mesa-libGL1 libxkbcommon0 fontconfig libdbus-1-3 libglib-2_0-0 libgthread-2_0-0` |

На x86_64 усе Python-пакеты ставяцца гатовымі; на іншых архітэктурах (ARM) для `pyooz`
можа спатрэбіцца кампілятар C++ (`g++` / `gcc-c++`).

Лаўнчар з усімі рухавікамі:

```sh
git clone https://github.com/stopthatnoise/belloc.git
cd belloc
python3 -m venv .venv
.venv/bin/pip install ".[launcher,unity,glacier,unreal,telltale]"
.venv/bin/python launcher/app.py
```

**Старэйшыя дыстрыбутывы** (Debian 12, Ubuntu 22.04, openSUSE Leap 15.6) маюць Python
ніжэй за 3.12. Тады Python 3.12 у хатнюю папку, без root, ставіць
[uv](https://docs.astral.sh/uv/getting-started/installation/) (пакеты Qt — з табліцы вышэй;
на Debian 12 і Ubuntu 22.04 замест `libglib2.0-0t64` — `libglib2.0-0`):

```sh
uv venv -p 3.12 .venv
uv pip install -p .venv/bin/python ".[launcher,unity,glacier,unreal,telltale]"
.venv/bin/python launcher/app.py
```

Каб паставіць менш, выберыце extras пад свае гульні:

| extra | гульні |
|---|---|
| — (толькі `launcher`) | Frostpunk, Control Resonant |
| `glacier` | 007 First Light |
| `unreal` | Clair Obscur: Expedition 33, Indiana Jones and the Great Circle |
| `unity` | Silver Pines, Probably Stolen, Pony Island, BATTLETECH |


## Steam і Proton

- **Дзе гульні.** Лаўнчар чытае `~/.local/share/Steam` (і `~/.steam/steam`) і ўсе
  бібліятэкі з `steamapps/libraryfolders.vdf` — бібліятэка на іншым дыску знойдзецца
  сама. Steam з Flatpak (`~/.var/app/com.valvesoftware.Steam/.local/share/Steam`)
  шукаецца таксама.
- **Proton.** Пераклады зроблены пад Windows-версіі гульняў. BATTLETECH і Pony Island
  маюць і Linux-версію; каб пераклад падышоў, у Steam выберыце для гульні Proton
  («Уласцівасці → Сумяшчальнасць») і дачакайцеся, пакуль Steam перакачае файлы.
- **Мова ў гульні.** Пераклад займае слот адной з моў гульні — лаўнчар піша, якую
  мову выбраць у наладах гульні.
- **Параметры запуску.** «Запусціць гульню» адкрывае `steam://rungameid/<appid>`, таму
  дзейнічаюць «Параметры запуску» гульні ў Steam (напр. `gamemoderun %command%` або
  `prime-run %command%` на ноўтбуках з дзвюма відэакартамі).

## Абмежаванні

- **Гульня запушчаная.** На Linux лаўнчар бачыць гульню, запушчаную праз Steam
  (працэс `reaper SteamLaunch AppId=<appid>`), і тады не чапае яе файлы. Гульню,
  запушчаную іначай, ён не бачыць — закрывайце яе перад усталёўкай.
- **Дзе ляжаць файлы.** Кэш (пакеты, вокладкі) — у `~/.cache/belloc` (`$XDG_CACHE_HOME`),
  яго можна чысціць. `launcher.json` з папкамі, пазначанымі ўручную, — у
  `~/.config/belloc` (`$XDG_CONFIG_HOME`); стары з `~/.cache/belloc` лаўнчар прачытае сам.
- **Толькі на Windows.** Пераклад Drunken Goddess Reflux на Linux пакуль не ставіцца:
  яго збірае праграма для Windows (`retoc.exe`). Лаўнчар пра гэта папярэджвае.
- **Ярлык у меню** робіць толькі пакет для NixOS.

## Абнаўленне

Сам сябе лаўнчар абнаўляе толькі на Windows (exe). На Linux паласа «Ёсць новы лаўнчар»
мае кнопку «Як абнавіць» — яна вядзе сюды.

- **NixOS:** `nix flake update belloc` у папцы канфігурацыі сістэмы і перабудова
  (`nixos-rebuild switch`).
- **git і venv:** у папцы лаўнчара
  ```sh
  git pull
  .venv/bin/pip install ".[launcher,unity,glacier,unreal,telltale]"
  ```
  (тыя ж extras, што і пры ўсталёўцы).
- **Пакет дыстрыбутыва** (калі з'явіцца, напр. AUR або Flatpak): праз менеджар пакетаў,
  як і астатнія праграмы.

## Тэсты

```sh
PYTHONPATH=core QT_QPA_PLATFORM=offscreen .venv/bin/python -X utf8 -m unittest discover -s tests
```

На Linux тэсты ідуць так жа, як на Windows; прапускаюцца толькі тыя, што правяраюць
`tasklist.exe` і ярлыкі Windows.

Праверкі CI запускаюцца ў PR. Пасля зліцця ў `main` яны не паўтараюцца.

- **Ubuntu** — калі ў PR змяняюцца толькі CSV перакладаў, гласарыі, `lint_allow.txt`,
  `STYLE.md`, `CHANGELOG.md` у папках гульняў, каталог з подпісам або `README.md`,
  запускаюцца толькі адпаведныя праверкі (`ci.yml`). Для CSV гэта праверка табліц,
  зборка пакета ў памяці і праверка ключоў гласарыя. Для каталога правяраюцца подпіс
  і змесціва без спампоўвання пакетаў, для README — лакальныя спасылкі і прыватныя шляхі.
- **Windows і Ubuntu** — калі ў PR ёсць іншыя змены або не ўдалося вызначыць спіс
  файлаў, запускаецца поўны набор тэстаў. У абодвух выпадках вынік дае праверка `tests`.
- **Fedora, Debian 13, Ubuntu 24.04, Arch і openSUSE Tumbleweed** — шлях з гэтага дакумента ў
  чыстым кантэйнеры: пакеты дыстрыбутыва, venv і pip, імпарт PySide6, тэсты і
  `--selftest`. Праверка запускаецца пры зменах ядра, лаўнчара, усталёўшчыка, тэстаў,
  `pyproject.toml` ці `distros.yml`, а таксама раз на тыдзень. Яе можна запусціць і ўручную.
- **NixOS** — зборка flake і `--selftest` пры зменах ядра, лаўнчара, `pyproject.toml`,
  файлаў Nix ці `nix.yml`.

Steam і гульняў у CI няма: тэсты працуюць на выдуманых бібліятэках і гульнях. Сапраўдны Steam
(дыстрыбутыва, Flatpak, Steam Deck) правяраецца ўручную перад рэлізам — па чэклісце з шаблона
issue [«Праверка на Linux перад рэлізам»](../.github/ISSUE_TEMPLATE/linux-check.md).
