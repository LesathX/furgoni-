# 🚚 FurgoniPro — App + Web per Controllo Furgoni

Piattaforma completa di gestione flotta furgoni aziendali con **App installabile** (PWA).

## ✨ Cosa include

- **Web App** completa + **App mobile installabile** (Android & iPhone)
- Autenticazione sicura per ogni dipendente
- Dashboard, Furgoni, Assegnazioni, Manutenzioni, Carburante, Report
- Design moderno stile app nativa (bottom navigation, icona, schermo intero)

---

## 🚀 Avvio locale

```bash
pip install -r requirements.txt
python server.py
```

Apri → **http://localhost:8080**  
Login: `admin@azienda.it` / `admin123`

---

## 📱 Come installare l'APP sul telefono

### Android (Chrome)
1. Apri il sito nel browser Chrome
2. Tocca il menu **⋮** → **“Installa app”** oppure **“Aggiungi a schermata Home”**
3. Conferma → l’icona FurgoniPro appare sulla home
4. Aprila: funziona a schermo intero come un’app vera

### iPhone / iPad (Safari)
1. Apri il sito in **Safari**
2. Tocca il pulsante **Condividi** (□↑)
3. Scorri e scegli **“Aggiungi a Home”**
4. Dai un nome e conferma
5. L’app appare sulla home e si apre senza barra del browser

### Computer (Chrome / Edge)
1. Apri il sito
2. Nella barra indirizzi compare l’icona **⊕ Installa**
3. Clicca e conferma

---

## 🌐 Mettere online (gratis)

### Render.com (consigliato)

1. Account gratis su [render.com](https://render.com)
2. **New +** → **Web Service**
3. Collega il repository GitHub (carica i file dello zip)
4. Impostazioni:
   - Build: `pip install -r requirements.txt`
   - Start: `python server.py`
5. Deploy → ottieni link pubblico tipo `https://furgoni-pro.onrender.com`
6. Da quel link puoi **installare l’app** su tutti i telefoni dell’azienda!

### Altre opzioni
- Railway.app
- Fly.io (`fly launch`)
- Qualsiasi VPS con Docker (`docker build & run`)

---

## Credenziali default

| Campo    | Valore             |
|----------|--------------------|
| Email    | admin@azienda.it   |
| Password | admin123           |

**Cambia la password dopo il primo accesso!**

## Variabili d'ambiente

| Variabile    | Descrizione                |
|--------------|----------------------------|
| `PORT`       | Porta (default 8080)       |
| `SECRET_KEY` | Chiave JWT (cambiala!)     |

---

Fatto con ❤️ per gestire la flotta in modo semplice e professionale.
