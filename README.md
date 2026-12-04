# Zakupy — lista zakupów jako aplikacja (PWA) z danymi w Home Assistant

Wspólna lista zakupów dla domowników:

- **osobna „aplikacja” na telefonie**: ikona na ekranie głównym, otwiera się od razu listę, bez interfejsu HA,
- **dane w Home Assistant**: encja `todo.zakupy`, plik `.storage/zakupy.data`, bez zewnętrznych serwerów,
- **zmiany na żywo**: to, co dopisze jeden domownik, inni widzą od razu,
- **baza produktów, która się uczy**: podpowiedzi według tego, co kupujesz najczęściej. „ser zolty”, „Żółty ser” i „ser żółty” to ten sam produkt, a drobne literówki też trafiają,
- **automatyczne kategorie** (nabiał, pieczywo, chemia…) w kolejności alejek. Jak raz poprawisz kategorię, aplikacja ją zapamięta,
- **ilość w tekście**: `6x mleko`, `500g szynka`, `2 jogurt`, `mleko x6`,
- **opcjonalny sklep** przy produkcie i filtr sklepu. Produkty bez sklepu widać w każdym sklepie,
- **działa offline**: w sklepie bez zasięgu odhaczasz i dopisujesz dalej, a zmiany wyślą się po odzyskaniu sieci,
- **powiadomienie w strefie sklepu**: wchodzisz do strefy „Lidl” i dostajesz listę rzeczy do kupienia,
- **Assist**: „dodaj mleko do zakupy” zadziała, bo lista to natywna encja `todo`.

## Instalacja

**HACS** (własne repozytorium): HACS → ⋮ → *Custom repositories* → `https://github.com/nawio07/ha-zakupy`, typ *Integration* → wyszukaj **Zakupy** → *Download* → restart HA. Aktualizacje pojawią się w HACS.

**Ręcznie:** skopiuj `custom_components/zakupy/` do `config/custom_components/` i zrestartuj HA.

Potem: **Ustawienia → Urządzenia i usługi → Dodaj integrację → Zakupy**.

## Telefon

1. Otwórz `https://<twój-adres-ha>/zakupy/`. Musi to być adres HTTPS, np. przez Cloudflare Tunnel, bo inaczej aplikacja nie zainstaluje się na ekranie głównym.
2. **Zaloguj przez Home Assistant**, swoim zwykłym kontem HA. Każdy domownik loguje się swoim kontem, dzięki czemu widać, kto co dopisał.
3. Dodaj do ekranu głównego:
   - **iPhone (Safari):** Udostępnij → *Do ekranu początkowego*
   - **Android (Chrome):** baner *Zainstaluj* albo ⋮ → *Dodaj do ekranu głównego*

Logowanie jest jednorazowe, aplikacja sama odświeża token.

> **Cloudflare Access:** jeśli przed HA stoi Cloudflare Access (dodatkowe logowanie Cloudflare), dodaj wyjątek *Bypass* dla ścieżki `/zakupy/*`. Bez Accessu nic nie trzeba robić.

## Sklepy i strefy

W aplikacji: ⚙️ → **Sklepy** → dodaj sklep i opcjonalnie przypisz mu strefę HA (strefy tworzysz w *Ustawienia → Obszary i strefy*).

## Powiadomienie w sklepie

Lokalizację do HA wysyła aplikacja **Companion HA**, z uprawnieniem do lokalizacji „Zawsze”. Musi być zainstalowana u każdego, kto ma dostawać powiadomienia. Nie trzeba jej otwierać.

Dodaj automatyzację (Ustawienia → Automatyzacje → ⋮ → Edytuj w YAML) i uzupełnij encje osób oraz usługi powiadomień:

```yaml
alias: Zakupy – przypomnienie w sklepie
mode: parallel
triggers:
  - trigger: state
    entity_id:
      - person.dawid
      - person.zona
variables:
  powiadom:
    person.dawid: notify.mobile_app_iphone_dawida
    person.zona: notify.mobile_app_telefon_zony
conditions:
  - condition: template
    value_template: >
      {{ trigger.from_state is not none
         and trigger.from_state.state != trigger.to_state.state
         and trigger.to_state.state not in ['home', 'not_home', 'unknown', 'unavailable'] }}
actions:
  - action: zakupy.get_items
    data:
      zone: "{{ trigger.to_state.state }}"
    response_variable: lista
  - condition: template
    value_template: "{{ lista.is_shop and lista.count > 0 }}"
  - action: "{{ powiadom[trigger.entity_id] }}"
    data:
      title: "🛒 {{ lista.shop }}: do kupienia {{ lista.count }}"
      message: "{{ lista.text }}"
      data:
        url: /zakupy/          # iPhone – dotknięcie otwiera listę
        clickAction: /zakupy/  # Android
        group: zakupy
```

Powiadomienie zawiera produkty przypisane do tego sklepu oraz produkty bez sklepu, pogrupowane według kategorii.

## Dla automatyzacji

| Co | Opis |
|---|---|
| `todo.zakupy` | stan = liczba produktów do kupienia; działają `todo.add_item`, `todo.get_items`, `todo.remove_completed_items` |
| `zakupy.add_item` | `text` (np. „6x mleko”), opcjonalnie `shop` |
| `zakupy.get_items` | opcjonalnie `shop` albo `zone` (nazwa lub `entity_id` strefy); zwraca `is_shop`, `shop`, `count`, `items`, `text` |

## Szczegóły

- Kupione pozycje trafiają do sekcji „W koszyku”. Przycisk *Wyczyść* je usuwa, a starsze niż 7 dni znikają same.
- Baza produktów: ⚙️ → **Baza produktów**. Tam zmienisz kategorię albo usuniesz pomyłkę.
- Kategorie: ⚙️ → **Kategorie**. Możesz zmieniać nazwę, ikonę i kolejność oraz dodawać nowe.
- Aplikacja jest serwowana przez HA pod `/zakupy/` bez logowania, ale to tylko pliki interfejsu. Dane są dostępne wyłącznie po zalogowaniu kontem HA, przez WebSocket API.
