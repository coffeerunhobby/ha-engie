# ENGIE România for Home Assistant

Unofficial Home Assistant integration for MyENGIE România accounts.

## What you can do with it

- See what you owe at every place, and get a notification before an invoice is late
- Follow gas and electricity consumption in the Energy Dashboard
- Be reminded when the self-reading window opens, and send the index without the app

## What it shows

Each place of consumption on the account becomes a device with:

- **Amount due** — the account balance for that place (negative means credit), with
  the invoice history as attributes
- **Last invoice**, **Last payment**
- **Due date** and **Due date (relative)** — the earliest unpaid invoice's deadline
- **Unpaid invoice** — a `problem` binary sensor, red from the day an invoice is issued
  until it is paid
- **Overdue** — also as a `problem` binary sensor, red on a dashboard card when an
  invoice is unpaid past its due date
- **Gas meter index** (m³) / **Electricity meter index** (kWh)
- **Self-reading window** and a **Self-reading open** binary sensor per metered service
- **Reading to submit** and **Submit reading** per metered service — see below

Billed monthly consumption (kWh, gas included — ENGIE converts it) is imported into
long-term statistics, so it can be added to the Energy Dashboard or charted with the
Statistics Graph card.

## Self-reading

ENGIE accepts one self-read meter index per metered service during a few days each
month. To send one from Home Assistant:

1. Enter the index in **Gas reading to submit** (or the electricity one). It shows
   ENGIE's last known index until you type yours; changing it sends nothing.
2. Press **Submit gas reading**.

The press is refused, with the reason and without contacting ENGIE, when the window
is closed, when an index was already sent from Home Assistant in this window, or when
the value is below the last known index (a meter cannot run backwards). If ENGIE
refuses the index, its own reason is shown. Nothing is ever sent automatically.

The button's attributes show what the next press will do: `will_submit_to_engie`,
`window_open`, `window_start`, `window_end`, `already_submitted_this_window` and
`engie_already_has_reading`. That last one means the distributor or the app was first:
the first press only tells you, and a second one within a minute sends anyway.

## Examples

A reminder when the self-reading window opens, and one three days before an invoice is
due. Replace `1234567890` with your place number, and check the entity ids against your
own: installs older than 0.3.0 keep slightly different ones.

```yaml
automation:
  - alias: "ENGIE: time to read the gas meter"
    triggers:
      - trigger: state
        entity_id: binary_sensor.engie_romania_1234567890_gas_self_reading_open
        to: "on"
    actions:
      - action: notify.notify
        data:
          message: "ENGIE accepts the gas meter index now."

  - alias: "ENGIE: invoice due soon"
    triggers:
      - trigger: time
        at: "09:00:00"
    conditions:
      - condition: template
        value_template: >
          {% set due = states('sensor.engie_romania_1234567890_due_date_relative') | as_datetime(none) %}
          {{ due is not none and 0 <= (due - now()).days < 3 }}
    actions:
      - action: notify.notify
        data:
          message: >
            {{ states('sensor.engie_romania_1234567890_amount_due') }} RON due to ENGIE.
```

## Installation

1. Open **HACS** (from Home Assistant 2026.11, the built-in **Marketplace**) and
   search for **ENGIE România**.
2. Select it, **Download**, then restart Home Assistant.
3. Add the integration as described under [Setup](#setup).

If the search finds nothing yet, add `https://github.com/coffeerunhobby/ha-engie`
as a custom repository of type **Integration** (HACS **⋮ → Custom repositories**)
and search again. To install by hand instead, copy `custom_components/engie_romania`
into your configuration's `custom_components` folder and restart.

## Setup

**Settings → Devices & services → Add integration → ENGIE România**, then:

- **E-mail**: the address you sign in to MyENGIE with.
- **Password**: your MyENGIE password.

Every place of consumption on the account is added automatically, as a device named
"ENGIE România" plus ENGIE's place number; rename it (for example to "Acasă") and its
entities follow. The address is shown as an attribute of **Amount due**. To change the
password later: the entry's **⋮ → Reconfigure**.

## Data updates

The integration asks MyENGIE every 6 hours: ENGIE bills monthly and the meter index
changes at most daily. To refresh sooner, call the `homeassistant.update_entity`
action on any of its entities, for example from an automation.

## Known limitations

- **Billed, not measured.** Consumption is what ENGIE invoiced for each month, estimates
  and corrections included. A correction shows as a negative month.
- **kWh for gas.** ENGIE bills gas in kWh; only the meter index is in cubic metres.
- **Three years of history** are available from ENGIE. Older months stay in Home
  Assistant once imported.
- **One reading per window.** When the distributor reads the meter, or an index is sent
  from the app, ENGIE takes no other for that period. The button says so once ENGIE
  shows the new index, which can take up to 6 hours to reach Home Assistant.
- Invoices cannot be paid or downloaded from Home Assistant.

## Troubleshooting

- **"Invalid e-mail or password"**: check that the same details work in the MyENGIE app.
  After changing the password there, use the entry's **⋮ → Reconfigure**.
- **Everything is unavailable**: MyENGIE did not answer, often during its maintenance.
  The integration tries again every 15 minutes; nothing needs to be done.
- **"Did not confirm the reading"**: the index may have arrived. Look in the MyENGIE app
  before pressing the button again.
- **A place is no longer yours**: once it has left your MyENGIE account, open its device
  and choose **⋮ → Delete**.
- **Reporting a problem**: attach the diagnostics file (**⋮ → Download diagnostics** on
  the entry) to an [issue](https://github.com/coffeerunhobby/ha-engie/issues). Account,
  place and meter numbers are removed from it.

## Removal

**Settings → Devices & services → ENGIE România**, then **⋮ → Delete** on the account.
This removes its devices, entities and the record of sent self-readings. Imported
consumption statistics stay in the database until you delete them under
**Developer tools → Statistics** (**Tools → Statistics** from Home Assistant 2026.11).

The password is stored encrypted (Fernet, via the `cryptography` package Home
Assistant already ships), with the key in a separate file.

Not affiliated with or endorsed by ENGIE. "ENGIE" and "MyENGIE" are trademarks of
their respective owners.
