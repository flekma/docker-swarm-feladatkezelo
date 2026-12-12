# Feladatkezelő – Docker Swarm projekt

Egyszerű, többkonténeres webalkalmazás (feladatlista), amely Docker Swarmban fut,
és egy Cloudflare Quick Tunnelen keresztül nyilvános URL-en is elérhető.
A felhasználó feladatokat vehet fel, listázhat és törölhet; az adatok PostgreSQL-ben tárolódnak.

## Architektúra

```
 Internet (böngésző, mobil)
        │  https://xxxx.trycloudflare.com
        ▼
 cloudflared (Quick Tunnel, a gépen fut)
        │  http://localhost:8080
        ▼
┌──────────────────────── Docker Swarm (stack: projekt) ───────────────────────┐
│                         overlay hálózat: appnet                              │
│                                                                              │
│  frontend (nginx) ×2  ──/api/──▶  backend (Flask API) ×2–3  ──▶  db (PostgreSQL) ×1
│  port 8080 publikálva             nincs publikált port            nincs publikált port
│                                                                   volume: db-data
└──────────────────────────────────────────────────────────────────────────────┘
        jelszó: Docker secret (db_password) – nincs a repóban
```

| Service    | Image                                   | Szerep                                                        | Replika |
|------------|-----------------------------------------|---------------------------------------------------------------|---------|
| `frontend` | `localhost:5000/feladat-frontend:1.0` (saját) | Webes felület + HTTP belépési pont, `/api/` továbbítása a backendnek | 2 |
| `backend`  | `localhost:5000/feladat-backend:1.0` (saját)  | REST API, üzleti logika, adatbázis-műveletek                  | 2 (→3)  |
| `db`       | `postgres:16.4-alpine`                  | Tartós adattárolás (`db-data` volume)                         | 1       |

**Megfelelés a követelményeknek**

- **3 különböző service**: frontend, backend, db – mind együttműködik.
- **Saját Dockerfile-ok és image-ek**: `frontend/Dockerfile`, `backend/Dockerfile`; minden image verziója rögzített (`nginx:1.27.2-alpine`, `python:3.12.7-slim`, `postgres:16.4-alpine`, `registry:2.8.3`, Python csomagok `==` verzióval).
- **Registry**: az image-ek egy Swarm service-ként futó helyi registrybe (`localhost:5000`) kerülnek, a stackfájl onnan hivatkozik rájuk (a hivatalos Docker „Deploy a stack to a swarm” útmutató módszere).
- **Overlay hálózat**: `appnet`; a service-ek név alapján érik el egymást (`backend`, `db`).
- **Csak a szükséges port publikált**: kizárólag a frontend 8080-as portja.
- **Tartós volume**: `db-data` a PostgreSQL adatkönyvtárához.
- **Replikák, healthcheck, restart**: frontend és backend állapotmentes, 2 replikával; mindhárom service-nek van healthchecke és `restart_policy: condition: any` szabálya.
- **Biztonság**: az adatbázis-jelszó Docker secretként jut a konténerekbe (`/run/secrets/db_password`), a backend nem root felhasználóval fut, a DB és a backend kívülről nem érhető el.

## Előfeltételek

- Docker Desktop (Windows / macOS) vagy Docker Engine (Linux)
- `cloudflared` (a nyilvános URL-hez)
- Egyetlen Swarm-node elegendő

## Build és deploy

A parancsok a projekt mappájában futtatandók (PowerShellben és Terminalban is működnek).

A projekt két fájlt használ:
- `compose.yml` (**Docker Compose**): helyi fejlesztés és gyors teszt egy gépen, Swarm nélkül; ez végzi az image-ek build-jét és registrybe töltését is.
- `stack.yml` (**Docker Swarm**): az „éles” telepítés replikákkal, overlay hálózattal, secrettel.

```bash
# 1. Swarm létrehozása
docker swarm init
docker node ls

# 2. Helyi registry indítása Swarm service-ként
docker service create --name registry --publish published=5000,target=5000 registry:2.8.3

# 3. Build + helyi teszt Docker Compose-zal (http://localhost:8081)
cp .env.example .env            # fejlesztői DB-jelszó, nem kerül a repóba
docker compose up -d --build
docker compose ps
docker compose down

# 4. Saját image-ek feltöltése a registrybe
docker compose push

# 5. Adatbázis-jelszó létrehozása Docker secretként (a jelszót cseréld le)
echo "SajatErosJelszo123" | docker secret create db_password -

# 6. Stack telepítése
docker stack deploy -c stack.yml projekt
docker stack services projekt
docker stack ps projekt
```

Az alkalmazás: <http://localhost:8080>

## Nyilvános elérés (Cloudflare Quick Tunnel)

```bash
cloudflared tunnel --url http://localhost:8080
```

A kiírt `https://….trycloudflare.com` cím a nyilvános URL. Ez ideiglenes: a tunnelnek és a gépnek
futnia kell a bemutató alatt. A bemutató után `Ctrl+C`-vel le kell állítani.

**Nyilvános URL:** `https://IDE-JON-AZ-AKTUALIS-URL.trycloudflare.com`

## Tesztelés

| Teszt | Parancs / lépés | Elvárt eredmény |
|-------|-----------------|-----------------|
| Funkcionális | Böngészőben új feladat felvétele, oldal frissítése | A feladat megjelenik a listában |
| Terheléselosztás | Oldal többszöri frissítése | A „kiszolgáló backend konténer” neve változik |
| Skálázás | `docker service scale projekt_backend=3` majd `docker service ls` | `projekt_backend` 3/3 |
| Hibatűrés | `docker rm -f $(docker ps -q -f name=projekt_backend -n 1)` majd `docker service ps projekt_backend` | A leállított task `Failed`, a Swarm újat indít, újra 3/3 |
| Perzisztencia | `docker rm -f $(docker ps -q -f name=projekt_db)` majd kb. 20 mp múlva az oldal frissítése | Új DB-konténer indul, a feladatok megmaradnak (volume) |
| Külső elérés | A trycloudflare URL megnyitása mobilneten | Az alkalmazás betölt és működik |

## Leállítás

```bash
docker stack rm projekt          # a stack törlése (a volume megmarad)
docker service rm registry
docker swarm leave --force       # Swarm megszüntetése
```

## Ismert korlátozások

- Egyetlen node: a hibatűrés csak konténer-szinten bizonyított, node-kiesés ellen nem véd.
- Az adatbázis egy példányban fut (nincs replikáció); a volume a node-hoz kötött.
- A helyi registry (`localhost:5000`) csak erről a gépről érhető el; több node esetén Docker Hub / GHCR kellene.
- A TryCloudflare URL ideiglenes, minden indításkor új címet kap; nincs hitelesítés az alkalmazásban.

## Mappaszerkezet

```
backend/      Flask API: app.py, requirements.txt, Dockerfile
frontend/     nginx: index.html, nginx.conf, Dockerfile
compose.yml   Docker Compose: helyi build és teszt
.env.example  minta a Compose fejlesztői jelszavához
stack.yml     Swarm stackfájl
```
