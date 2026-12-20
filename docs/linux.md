# Лаўнчар на Linux

Лаўнчар (`launcher/app.py`) працуе і на Linux: шукае гульні Steam, ставіць, абнаўляе і
выдаляе пераклады, як на Windows. Exe-файлаў для Linux няма — лаўнчар запускаецца з
зыходнікаў: на NixOS праз flake, на іншых дыстрыбутывах — праз Python.

Праверана на NixOS са Steam з nixpkgs (`programs.steam`), гульня — Frostpunk праз Proton.
Іншыя гульні і дыстрыбутывы правяраюцца толькі тэстамі ў CI (`ubuntu-latest`).

## NixOS

Flake — у галіне `nix-flake` форка
[murlakatam/belloc](https://github.com/murlakatam/belloc/tree/nix-flake): пакет
(`nix/package.nix`) і модуль NixOS (`nix/module.nix`). У `flake.nix` сістэмы:

```nix
inputs.belloc = {
  url = "github:murlakatam/belloc/nix-flake";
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
Probably Stolen, Pony Island і BATTLETECH — `UnityPy`; у nixpkgs іх няма, і ўсталёўка
перакладу такіх гульняў скончыцца памылкай. Праверыць пакет: `belloc --selftest /tmp/st`
і `/tmp/st.txt` (радкі з `ПАМЫЛКА` — менавіта гэтыя бібліятэкі).

## Іншыя дыстрыбутывы

Патрэбны Python 3.12 або навейшы, git і кампілятар C++ (для `pyooz`). На Ubuntu і Debian
Qt патрабуе яшчэ некалькі сістэмных бібліятэк:

```sh
sudo apt install python3-venv g++ libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3 libglib2.0-0t64
```

Лаўнчар з усімі рухавікамі:

```sh
git clone https://github.com/stopthatnoise/belloc.git
cd belloc
python3 -m venv .venv
.venv/bin/pip install ".[launcher,unity,glacier,unreal,telltale]"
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
`tasklist.exe` і ярлыкі Windows. CI запускае іх на `windows-latest` і `ubuntu-latest`.
