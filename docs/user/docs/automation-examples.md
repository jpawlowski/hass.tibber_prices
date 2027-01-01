# Automation Examples

This guide shows you how to **practically use** all the features of the Tibber Prices integration — sensors, binary sensors, and scheduling actions — for real-world energy optimization.

:::tip Entity ID tip
`<home_name>` is a placeholder for your Tibber home display name in Home Assistant. Entity IDs are derived from the displayed name (localized), so the exact slug may differ. **Can't find a sensor?** Use the **[Entity Reference (All Languages)](sensor-reference.md)** to search by name in your language.
:::

:::caution Adapt before using
Replace all **Entity IDs** (e.g., `sensor.<home_name>_...`, `switch.dishwasher`) with IDs from your own setup. Adjust thresholds, temperatures, and device names to match your devices.
:::

---

## Two Approaches to Energy Optimization

The integration provides **two complementary ways** to save on electricity. Understanding when to use which is key:

```mermaid
flowchart TD
    Q["What kind of device?"] -->|"Fixed runtime<br/>(dishwasher, dryer)"| A["🗓️ Scheduling Actions<br/>find_cheapest_block / schedule"]
    Q -->|"Flexible runtime<br/>(EV, pool pump)"| B["🗓️ Scheduling Actions<br/>find_cheapest_hours"]
    Q -->|"Continuous / modulating<br/>(heat pump, battery)"| C["📊 Sensor-Based<br/>React in real time"]
    Q -->|"Multiple appliances<br/>shared circuit"| D["🗓️ Scheduling Actions<br/>find_cheapest_schedule"]

    A --> E["Plan once → execute on time"]
    B --> E
    D --> E
    C --> F["Adjust continuously<br/>as prices change"]

    style A fill:#e6f7ff,stroke:#00b9e7
    style B fill:#e6f7ff,stroke:#00b9e7
    style D fill:#e6f7ff,stroke:#00b9e7
    style C fill:#e6fff5,stroke:#00c853
```

### Scheduling Actions vs. Sensor-Based Automations

| | Scheduling Actions (`find_*`) | Sensor-Based (binary sensors + trends) |
|--|-------------------------------|---------------------------------------|
| **How it works** | Call action once → get exact start/end times | React when sensor state changes |
| **Best for** | Appliances with fixed runtime, precise planning | Continuous or modulating devices |
| **Typical devices** | Dishwasher, washing machine, dryer, EV | Heat pump, home battery, water heater |
| **Planning horizon** | Up to 48h ahead, with full cost estimate | Real-time, reacts as prices evolve |
| **Complexity** | Simple: one action call, clear result | Flexible: combine multiple sensors |
| **Multi-appliance** | Built-in overlap prevention | Manual coordination required |
| **HA restart** | Schedule survives via `input_datetime` pattern | Sensors auto-recover, no state lost |

:::tip Rule of thumb
**"I need to start my device at an exact time"** → Use a scheduling action.
**"I need my device to react as prices change throughout the day"** → Use sensors.
**"I want both"** → Combine them (see [Advanced Combinations](#combining-sensors-and-actions)).
:::

---

## Appliance Scheduling with Actions

Use scheduling actions when you know **how long** a device needs to run and want the integration to find the **cheapest window** for it.

The blueprints with a deadline can take it from a helper, so you can change it on a dashboard: select a time or date and time helper in the field that starts with **Override**. Durations work the same way with a number helper in minutes.

### The Restart-Safe Pattern

All action-based automations in this guide use `input_datetime` helpers to store the planned start time. This ensures the schedule **survives HA restarts** — unlike `delay` which is lost when HA restarts.

**Setup:** Create an `input_datetime` helper per appliance in **Settings → Devices & Services → Helpers → Create Helper → Date and/or time** (choose "Date and time").

```mermaid
sequenceDiagram
    participant T as ⏰ Time Trigger
    participant A as 📋 Planning Automation
    participant S as ⚡ Scheduling Action
    participant H as 💾 input_datetime Helper
    participant X as ▶️ Execution Automation

    T->>A: 20:00 — "Plan tonight"
    A->>S: find_cheapest_block (2h, 22:00–06:00)
    S-->>A: Best window: 02:00–04:00
    A->>H: Store start time: 02:00
    Note over H: Survives HA restart ✓
    H->>X: 02:00 — time trigger fires
    X->>X: Start appliance<br/>(Home Connect / smart plug)
```

### Appliance blueprints: dishwasher, washing machine, dryer

There is one blueprint per integration. You pick the type of appliance when you create the automation.

The integration can install these four for you. Nothing is installed until you ask for it: open **Settings > Devices & services > Tibber Prices & Planning > Configure > Blueprints** and select the ones you want. You then find them under **Settings > Automations & scenes > Blueprints**.

- Selected blueprints are overwritten with every new version of the integration. To change one, copy it under another name.
- A blueprint you deselect is deleted. If an automation uses it, or any automation is disabled, it stays and is no longer updated. The same happens when you delete the integration's last entry. Your own files and copies are never touched.
- The setting applies to all your homes.

| Your appliance is connected through | Appliances | Blueprint |
|---|---|---|
| [Home Connect Local](https://github.com/chris-mc1/homeconnect_local_hass) or [Home Connect Direct](https://github.com/Asmir1975/homeconnect_direct) | all three | Tibber Prices: Appliance (Home Connect Local / Direct) |
| [Home Connect Alt](https://github.com/ekutner/home-connect-hass) | all three | Tibber Prices: Appliance (Home Connect Alt) |
| [Home Connect](https://www.home-assistant.io/integrations/home_connect/) | dishwasher, washing machine | Tibber Prices: Appliance (Home Connect) |
| A smart plug | all three | Tibber Prices: Appliance (Smart Plug) |

An update overwrites changes you made to these files. To adapt one, use **Take control** in the automation editor, or save a copy under another name.

:::warning Experimental blueprints
A delayed start has been tried with Home Connect Alt and Home Connect Direct on Bosch appliances. The Home Connect and smart plug blueprints have only run against simulated appliances. Watch the first runs.
:::

The older blueprints with one file per appliance type, and the **Notify Residents** script that went with them, have been removed. A copy you imported keeps working, but gets no updates.

**What all of them do:**

- A notification shows start, finish and the price compared with starting now. Select the phones under **Phones** and German, English, Dutch, Norwegian or Swedish under **Language of the notifications**. In a household, whoever loads is often not whoever unloads: put the phones for the plan under **Phones** and, if others should get the finished message and the reminders, those under **Phones for finished and reminders**. The first preview goes to every phone. Whoever taps one of its buttons gets the following previews alone, on all their devices, for up to 3 hours while at home, and the first preview is removed from the other phones at once; withdrawing Remote Start removes it from all of them; the message that the program is set or started goes to all again and replaces the first preview on the other phones. With **Only phones whose owner is home** (on by default), a phone whose owner is away is skipped (see **Several devices of one person** below); if all the phones for the plan are away when the smart plug switches on, all of them are told. The finished message is not repeated for someone who comes home later. While nobody is home, the reminders wait; within 5 minutes of someone arriving the first one comes, with the real waiting time, and the hours set in **Remove the reminders after** count from then. After 7 days without anyone to tell, the reminders end. When a reminder goes to more than one person, it carries the button **I'll take care of it** instead of **Snooze 30**. Whoever taps it is told to the others, whose reminder is replaced by that note, and from then on only the devices of that person get the reminders. After 3 hours, or as soon as that person is away, they go to everyone again. Removing a notification always reaches every phone, so none keeps an outdated one.
- **Several devices of one person:** you can select a phone, a tablet and a computer with the Home Assistant app together. Assign their device trackers to the person under **Settings → People**: the blueprint then goes by whether that person is home and treats the devices as one. For a device you do not want to assign, such as a computer that stays at home or one without a tracker, use a label instead: create one per person under **Settings → Areas, labels & zones → Labels** (for example "Julian's devices") and give it to the person's entity (**Settings → Devices & services → Entities**) and to the device. The device then behaves like that person's phone, and its own tracker only counts while Home Assistant does not know where the person is. An assigned tracker takes precedence over a label. A label that several people have is ignored, and so are the labels of a device that match more than one person. Without a person or a label, each device counts for itself, and its own tracker decides; a computer that stays at home then keeps getting messages while you are away, so the reminders do not wait for your return, and it counts as somebody else who could take care of the load. The same goes for a device without a tracker, which always gets the messages. If you want the reminders to wait in that case as well, add your own presence to **Conditions for finished and reminder notifications**. If a computer makes Home Assistant think you are home while you are out, leave its tracker out of the person and use the label. **I'll take care of it** and the rule that later previews go only to whoever changed the plan work for the first six devices of each list.
- The buttons **Finish earlier**, **Finish later** and **No delay** change the plan. Under **Buttons under the plan** you choose which ones the notification shows.
- Waiting has to pay off: if the cheapest window saves less than **Minimum savings for waiting** (2 per kWh, counted in ct, øre or pence whichever unit your prices are shown in; for kroner, set about 20) compared with starting right away, the program starts right away and the notification says why. 0 always waits for the cheapest window. The smart plug blueprint does this only once **Earliest start** has passed.
- At night, from **Night starts** until **Must finish by**, a program that would end while you sleep waits for the cheapest window, however little that saves. Both times can come from a helper that you change on a dashboard (**Override: Night starts**, **Override: Must finish by**).
- **Finish close to getting up** (on for a washer and a dryer) lets a program that ends during the night end as late as it can, while costing at most the minimum savings more than the cheapest window. A wash therefore ends before the price rises in the morning, also if you get up late.
- **Drying afterwards** (washer only, off by default): enter how long your dryer usually takes. The washer then starts where washing and drying together are cheap, early enough that you can move the laundry before the night, or so that it ends shortly before you get up and the dryer has its cheapest window in the three hours after. Only the washer is started.
- **With or without the dryer**: if not every load goes into the dryer, the plan of a washer shows the button **This time without dryer**. It plans anew at once and applies to this load only; the next load follows the usual setting again. With a smart plug, a new plan that says to start right away still waits two minutes, so you can take the choice back. To change the usual setting on a dashboard, create a toggle helper and select it under **Laundry usually goes into the dryer**. While it is off, washers are planned without the dryer, and the button reads **This time with dryer**. If you set only the helper and leave **Drying afterwards** at 0, two hours of drying are assumed. The button needs the **Memory** helper and does not appear if you set a limit under **Start at the latest after**. If you chose your buttons yourself under **Buttons under the plan**, add **With or without dryer** there. Android shows only the first three buttons, so deselect one of the others there.
- **Loads still to wash** (washer only) is for a laundry day: choose a number helper and set it to the number of loads before you start. Each load is planned when you load it, leaves time for the others before the night, and counts the helper down when it ends (with Home Connect, not after programs shorter than 14 minutes, such as draining or spinning). Where the time gets short, a load does not wait. When the night starts, the helper is set to 0, so loads you did not get to are forgotten. With **Series ends when nobody is home**, the same happens after nobody has been home for two hours (**Away for**).
- **Start at the latest after** keeps wet laundry from waiting: a dryer starts within 3 hours, whatever the prices.
- When the program ends, a last notification replaces the previous one. With **Conditions for finished and reminder notifications** you can limit sound and reminders, for example to the times you are at home. Otherwise the finished notification arrives silently, with the same text.
- With an **Energy meter** and the **Current price** sensor, that notification also shows consumption, cost and the difference to starting right away.
- **Unload reminders** come until you unload the appliance, each with buttons to snooze. A washer reminds after 30 minutes and then more often, a dryer and a dishwasher after 60 minutes. **First unload reminder after** changes that time (0 keeps the usual one), and **Remove the reminders after** takes the notification off your phone that many hours (12 by default) after the first reminder reached a phone, even if nobody opened the door. Opening the door ends the reminders and sends a short confirmation that disappears after 5 minutes. **What an opened door means** decides how it reads: **Automatic** says emptied for a washer and a dryer and only opened for a dishwasher, which is often opened to let the steam out. **Ignored, I tap Emptied** keeps the reminders going until you tap **Emptied** on one of them. With Home Connect, switching a washer or a dryer off ends them too, also when you do that before you open the door, and so does one that switches itself off after its program. A dishwasher keeps reminding until its next program runs, because many switch themselves off with the dishes still inside. No reminder comes while the appliance is disconnected, and after 2 minutes the last one is taken away. The times are kept in the memory helper, so reminders survive a restart of Home Assistant.
- If someone presses Start on a Home Connect appliance while the plan waits, it runs at once and the plan is lost. You get a notice that says so. With a button in **Button to cancel a program started by hand**, usually **Stop program**, the program is cancelled instead and you are asked to enable Remote Start again. Both need the **Memory** helper.
- A washer should stand open after a wash, so the drum can dry. If its door is closed and no program is started, you are asked to open it again. **Remind to leave the door open** sets how long that takes (10 minutes, 0 turns it off). With Home Connect, the appliance has to stay switched on for that time. The smart plug blueprint needs a **Door** contact and a **Power** sensor for this; it also notices when you unloaded before it saw the program end, and then sends no reminders.
- To change the deadline or a duration on a dashboard, create a helper and select it in the field that starts with **Override**.
- If nothing fits before your deadline, or there are no prices, the program starts right away (a smart plug not before **Earliest start**).
- The buttons, costs and reminders need a **text** helper under **Memory**, with its **Maximum length** set to 255; if it holds less, the blueprint tells you in Home Assistant and does without the memory, and the smart plug blueprint does nothing until you change it. Use one helper per appliance. The smart plug blueprint always needs it, because it holds the planned start.

#### With Home Connect: close the door and enable Remote Start

These blueprints need no planning time: you select the program, close the door and enable Remote Start. The program goes to the appliance with a delay, so the appliance counts down itself and a restart of Home Assistant changes nothing afterwards.

- The order depends on your appliance. With the buttons inside the door, enable Remote Start first and then close the door; the program is sent right after closing. With the buttons outside, close the door first and then enable Remote Start; the program is sent after **Delay after enabling Remote Start** (30 seconds), which is also your time for the buttons in the preview. **OK, set it now** sends it without waiting. It is the last button, so Android, which shows three, leaves it out.
- A dishwasher gets a delayed start, a washer or dryer a finish time. If your appliance rejects the program, set **Delay type** yourself; a washer may not offer **Start in** at all. Should the program run although a delay was sent, the message says that it started without delay. With a **Memory** helper and **Delay type** on automatic, the next plan then uses the other delay type.
- **Program duration** depends on the integration:
    - Local and Direct: **Remaining Program Time** on a dishwasher, **Estimated total program time** on a washer or dryer. The remaining time of a washer or dryer stays at 0 until the program runs. With German names in Home Assistant, the estimated total time of a washer or dryer appears as **Geschätzte Verbleibende Programmlaufzeit**; there, the one without **Geschätzte** is the wrong one. If no duration is reported, the message says that the fallback duration is assumed. With a **Memory** helper, the duration shown as a program starts is used where none is reported beforehand.
    - Home Connect Alt: **Estimated Total Program Time**, on a dishwasher **Remaining Program Time**.
    - Home Connect: the **Finish in relative** number of a washing machine. A dishwasher reports no duration, so enter it under **Program duration** in **Schedule**.
- With Home Connect and Home Connect Alt, select the sensor under **Time the program takes, once started** (**Program finish time** or **Remaining Program Time**). If the program takes longer or shorter than assumed, the message names the real end and tells you when that is after your deadline. With a **Memory** helper, the duration is also read as a program starts and used the next time, so a dishwasher that reports it only once it runs is covered from its second program on.
- Home Connect Local and Direct disable the **Remote start allowed** entity by default. Enable it on the device page before you create the automation.
- Home Connect Alt must use the translation mode **local**, the default.
- With **Anti-crease setting** (Local, Direct and Alt), the notifications of a dryer tell you how long that phase still runs.
- A dryer's operation state stays at run until the anti-crease phase is over, and says nothing if you end that phase early. With a **Memory** helper, the blueprint therefore takes the earlier signal, so the finished message and the reminders start with anti-crease: select **Process phase** (Local, Direct and Alt) and, on Home Connect Direct, **Message**. Home Connect Alt also uses the appliance's drying finished event without a sensor. Without the helper or a signal, the message comes when the operation state says finished. A signal that falls into a lost connection is not made up for.

#### With a smart plug

Your appliance must start its program by itself when the power comes back. Load it, select the program and leave the plug switched off.

- The plan is made every day at **Planning time**, or when you press the button you select under **Plan now button**. The plug is not switched on before **Earliest start**. A time after midnight, such as 01:00, means the coming night; at 00:00 it may start at any time.
- With the **Power** sensor, the run ends when the appliance stops drawing power. Without it, the run ends after **Program duration**.
- With a **Door** contact, opening it ends the reminders. Without one, the notifications have an **Emptied** button.

### Plan before tomorrow's prices are known

Tomorrow's prices are published in the early afternoon. Load the dishwasher at 10:00 with "done by 7 tomorrow", and the night, often the cheapest time, is not priced yet. The appliance blueprints and the EV charging blueprint do not settle for the best of what is known then:

- Where the best time among the known prices has the level cheap or very cheap, they take it. A dishwasher loaded at 09:00, with a cheap stretch at midday, runs at midday.
- Otherwise they set the start to the latest one that still meets the deadline, and say so.
- When the prices arrive, they plan again and send the new start. They also look again after a restart of Home Assistant, when you change the deadline helper, and every quarter hour from 13:00 in case the news was missed.
- If the prices never arrive, or the action fails, the program starts at that latest moment, so it is still done in time.
- **Start at the latest after** counts from the first plan, not from each new one.

So, unless it is cheap by its level, an hour before the prices are published is passed over in favor of what the night may offer. Where there is no level, for example without enough price history or with a constant price, the blueprints wait too. **No delay** starts at once.

A waiting plan is given up only when you say so:

- **Smart plug:** switching the plug on keeps the plan. It is dropped, with a notification, once a program ran: the power sensor shows it for five minutes, or without a sensor the plug was on for the whole program time.
- **EV charging:** a charger switched on for less than five minutes keeps the plan, and so does one that was on before the plan was made. With a battery sensor, the level also has to have risen.
- **Home Connect:** **Finish earlier** and **Finish later** move the time the program is sent at, and keep holding it until then.
- **This time without dryer** and **This time with dryer** plan the load again. It keeps waiting, with a latest start that leaves time for the dryer or not.

At the latest start something always happens. If a held program cannot be sent, because Remote Start is off, the door is open or the appliance is asleep or not connected, you are told at once; a connection that was just lost gets five minutes to come back. It is still sent if the appliance is ready within the next two hours, and the plan is dropped after that. A plan left over for longer, for example after a long outage, is dropped too. Nothing starts on a later day. A start after the latest one says that the deadline is missed.

For EV charging the car is charged at the latest start even without a plan, when the prices cannot be read or no hours are found. Without a notification service this appears under **Notifications** in Home Assistant.

With the appliance blueprints, a time that was announced as fixed, chosen with a button or sent never moves by itself. If you move your deadline before it, the time stays and you are told that it now ends after the deadline. The smart plug's daily planning time leaves such a time alone too; it is for a new load, and the planning button still plans anew.

A charge that is longer than the EV charging window starts no earlier than the window. The window is the one that starts on the day of the planning time; if that has already ended, it is the next day's. If you change the deadline helper after the charge was planned, it counts from the next plan on.

With a smart plug this needs nothing from you. With Home Connect the appliance cannot move a delayed start once it has it, so the blueprint keeps the program back and sends it later. That needs the **Memory** helper, and Remote Start has to stay on; without the helper the program is sent at once, planned with the prices known then. For EV charging, select an `input_boolean` as **Waiting marker** so a restart takes the waiting plan up again; without it a restart drops the plan.

To build this yourself, see [How far the prices are known](scheduling-actions.md#how-far-the-prices-are-known).

### Dishwasher: Find Cheapest 2-Hour Window Tonight

The classic use case. Every evening at 20:00, the automation plans when to start the dishwasher overnight.

For a ready-made setup, use one of the [appliance blueprints](#appliance-blueprints-dishwasher-washing-machine-dryer).

**Prerequisite:** Create an `input_datetime` helper named `input_datetime.dishwasher_start` (type: Date and time).

<details>
<summary>Show YAML: Dishwasher — Plan + Execute (2 automations)</summary>

```yaml
automation:
    # Automation 1: Plan the cheapest time (runs every evening)
    - alias: "Dishwasher - Plan Cheapest Start Time"
      trigger:
          - platform: time
            at: "20:00:00"
      action:
          - service: tibber_prices.find_cheapest_block
            data:
                duration: "02:00:00"
                search_start_time: "22:00:00"
                search_end_time: "06:00:00"
                search_end_day_offset: 1
            response_variable: result
          - if: "{{ result.window_found }}"
            then:
                - service: input_datetime.set_datetime
                  target:
                      entity_id: input_datetime.dishwasher_start
                  data:
                      datetime: "{{ result.window.start }}"
                - service: notify.mobile_app
                  data:
                      title: "🍽️ Dishwasher Planned"
                      message: >
                          Start at {{ result.window.start | as_datetime | as_local
                          | as_timestamp | timestamp_custom('%H:%M') }}.
                          Avg price: {{ result.window.price_mean | round(1) }}
                          {{ result.price_unit }}.

    # Automation 2: Execute at the planned time
    - alias: "Dishwasher - Start at Planned Time"
      trigger:
          - platform: time
            at: input_datetime.dishwasher_start
      action:
          - service: switch.turn_on
            target:
                entity_id: switch.dishwasher_smart_plug
```

</details>

**How it works:**

1. At 20:00, calls `find_cheapest_block` to find the cheapest contiguous 2h window between 22:00 and 06:00
2. Stores the start time in an `input_datetime` helper (survives HA restarts)
3. A second automation triggers at the stored time and starts the appliance

:::tip Home Connect appliances
For **Bosch/Siemens** appliances with Home Connect, use the [appliance blueprints](#appliance-blueprints-dishwasher-washing-machine-dryer) instead — they handle `StartInRelative` / `FinishInRelative` automatically. You can also import a blueprint and use **"Take Control"** in the automation editor to customize it.
:::

### Washing Machine: Cheapest Window Overnight

Same pattern as the dishwasher — change the `duration` to match your program (ECO 40-60 ~1:30h, Cotton 60°C ~2:00h) and swap the entity IDs.

For a ready-made setup, use one of the [appliance blueprints](#appliance-blueprints-dishwasher-washing-machine-dryer).

**Prerequisite:** Create an `input_datetime` helper named `input_datetime.washing_machine_start` (type: Date and time).

The YAML is identical to the [dishwasher example above](#dishwasher-find-cheapest-2-hour-window-tonight) — just adjust `duration`, helper name, and switch entity.

### Dryer: Cheapest Window Overnight

Same pattern again — dryer programs are typically shorter (45 min–1:15h depending on load and program).

For a ready-made setup, use one of the [appliance blueprints](#appliance-blueprints-dishwasher-washing-machine-dryer).

**Prerequisite:** Create an `input_datetime` helper named `input_datetime.dryer_start` (type: Date and time).

The YAML is identical to the [dishwasher example above](#dishwasher-find-cheapest-2-hour-window-tonight) — just change `duration` to `"01:00:00"`, helper name, and switch entity.

### Two Independent Appliances: No Overlap, Each at Its Cheapest

When running multiple **independent** appliances overnight (e.g., dishwasher + dryer that don't depend on each other), `find_cheapest_schedule` ensures they don't overlap and each gets its own cheapest slot.

**Prerequisite:** Create `input_datetime.dishwasher_start` and `input_datetime.dryer_start` helpers.

<details>
<summary>Show YAML: Multi-Appliance Overnight Schedule</summary>

```yaml
automation:
    - alias: "Kitchen + Laundry - Plan Overnight Schedule"
      description: "Schedule dishwasher + dryer overnight without overlap"
      trigger:
          - platform: time
            at: "21:00:00"
      action:
          - service: tibber_prices.find_cheapest_schedule
            data:
                tasks:
                    - name: dishwasher
                      duration: "02:00:00"
                    - name: dryer
                      duration: "01:00:00"
                gap_minutes: 15
                search_start_time: "22:00:00"
                search_end_time: "07:00:00"
                search_end_day_offset: 1
            response_variable: schedule
          - if: "{{ schedule.all_tasks_scheduled }}"
            then:
                - service: input_datetime.set_datetime
                  target:
                      entity_id: input_datetime.dishwasher_start
                  data:
                      datetime: >
                          {{ schedule.tasks | selectattr('name', 'eq', 'dishwasher')
                          | map(attribute='start') | first }}
                - service: input_datetime.set_datetime
                  target:
                      entity_id: input_datetime.dryer_start
                  data:
                      datetime: >
                          {{ schedule.tasks | selectattr('name', 'eq', 'dryer')
                          | map(attribute='start') | first }}
                - service: notify.mobile_app
                  data:
                      title: "🧺 Appliances Planned"
                      message: >
                          Dishwasher: {{ (schedule.tasks | selectattr('name', 'eq', 'dishwasher')
                          | map(attribute='start') | first) | as_datetime | as_local
                          | as_timestamp | timestamp_custom('%H:%M') }}
                          Dryer: {{ (schedule.tasks | selectattr('name', 'eq', 'dryer')
                          | map(attribute='start') | first) | as_datetime | as_local
                          | as_timestamp | timestamp_custom('%H:%M') }}
                          Total cost: ~{{ schedule.total_estimated_cost | round(1) }}
                          {{ schedule.currency }}

    # Execution automations (one per appliance)
    - alias: "Dishwasher - Start at Planned Time"
      trigger:
          - platform: time
            at: input_datetime.dishwasher_start
      action:
          # For Home Connect, use the dedicated blueprints instead
          - service: switch.turn_on
            target:
                entity_id: switch.dishwasher_smart_plug

    - alias: "Dryer - Start at Planned Time"
      trigger:
          - platform: time
            at: input_datetime.dryer_start
      action:
          - service: switch.turn_on
            target:
                entity_id: switch.dryer_smart_plug
```

</details>

**Why `find_cheapest_schedule` instead of separate `find_cheapest_block` calls?**
If you call `find_cheapest_block` separately for each appliance, they might both pick the **same** cheap window. `find_cheapest_schedule` reserves each slot exclusively — the dryer gets the next-cheapest window after the dishwasher claims its slot, with a 15-minute gap between them.

:::tip `sequential: true` for ordered workflows
By default, `find_cheapest_schedule` optimizes purely for price — the dryer might be scheduled **before** the dishwasher. This is fine for independent appliances. For sequential workflows (e.g., washing machine → dryer), add `sequential: true` — see the next example.
:::

### Washing Machine → Dryer: Sequential Scheduling

When the dryer **must** run after the washing machine, use `sequential: true` to guarantee declaration-order scheduling. The scheduler places each task after the previous one finishes (plus gap).

**Prerequisite:** Create `input_datetime.washing_machine_start` and `input_datetime.dryer_start` helpers.

<details>
<summary>Show YAML: Sequential Washer → Dryer</summary>

```yaml
automation:
    - alias: "Laundry - Plan Sequential Wash + Dry"
      description: "Washing machine first, then dryer — guaranteed order"
      trigger:
          - platform: time
            at: "21:00:00"
      action:
          - service: tibber_prices.find_cheapest_schedule
            data:
                sequential: true
                gap_minutes: 15
                search_start_time: "22:00:00"
                search_end_time: "08:00:00"
                search_end_day_offset: 1
                tasks:
                    # Order matters! Washer runs first, dryer after.
                    - name: washing_machine
                      duration: "01:30:00"
                    - name: dryer
                      duration: "01:00:00"
            response_variable: schedule

          - if: "{{ schedule.all_tasks_scheduled }}"
            then:
                - service: input_datetime.set_datetime
                  target:
                      entity_id: input_datetime.washing_machine_start
                  data:
                      datetime: "{{ schedule.tasks[0].start }}"
                - service: input_datetime.set_datetime
                  target:
                      entity_id: input_datetime.dryer_start
                  data:
                      datetime: "{{ schedule.tasks[1].start }}"
                - service: notify.mobile_app
                  data:
                      title: "🧺 Laundry Planned"
                      message: >
                          Washing: {{ schedule.tasks[0].start | as_datetime
                          | as_local | as_timestamp
                          | timestamp_custom('%H:%M') }}–{{ schedule.tasks[0].end
                          | as_datetime | as_local | as_timestamp
                          | timestamp_custom('%H:%M') }}
                          ({{ schedule.tasks[0].price_mean | round(1) }}
                          {{ schedule.price_unit }})
                          Dryer: {{ schedule.tasks[1].start | as_datetime
                          | as_local | as_timestamp
                          | timestamp_custom('%H:%M') }}–{{ schedule.tasks[1].end
                          | as_datetime | as_local | as_timestamp
                          | timestamp_custom('%H:%M') }}
                          ({{ schedule.tasks[1].price_mean | round(1) }}
                          {{ schedule.price_unit }})
                          Total: {{ schedule.total_estimated_cost | round(2) }}
                          {{ schedule.price_unit }}

    # Execution automations
    - alias: "Washing Machine - Start at Planned Time"
      trigger:
          - platform: time
            at: input_datetime.washing_machine_start
      action:
          # For Home Connect, use the dedicated blueprints instead
          - service: switch.turn_on
            target:
                entity_id: switch.washing_machine_smart_plug

    - alias: "Dryer - Start at Planned Time"
      trigger:
          - platform: time
            at: input_datetime.dryer_start
      action:
          # For Home Connect, use the dedicated blueprints instead
          - service: switch.turn_on
            target:
                entity_id: switch.dryer_smart_plug
```

</details>

**How it works:**

1. With `sequential: true`, the scheduler places the washing machine first at its cheapest window
2. The dryer's search window starts **after the washer ends + 15 min gap** — guaranteed order
3. The 15-minute gap gives you time to transfer laundry (adjust or remove as needed)

### Laundry Day Pipeline: Multiple Loads with Price Optimization

When you have a full laundry day (2–3 loads that each need washing and drying), managing the timing manually is tedious. The **Laundry Day Pipeline** blueprint automates the entire process:

```mermaid
sequenceDiagram
    participant U as 👤 You
    participant B as 🤖 Blueprint
    participant T as ⚡ Tibber Prices
    participant W as 👕 Washer
    participant D as 🌀 Dryer

    U->>B: Turn on "Laundry Day" toggle
    B->>T: find_cheapest_block (wash 1)
    T-->>B: Best window: 08:15–09:45
    B->>W: Start wash 1
    Note over W: Washing... (90 min)
    B-->>U: 📱 "Wash 1 done! Transfer to dryer"
    U->>U: Transfer laundry
    B->>T: find_cheapest_block (dry 1)
    T-->>B: Best window: 10:15–11:15
    B->>D: Start dryer 1
    Note over D,W: Pipeline: dryer runs while...
    B->>T: find_cheapest_block (wash 2)
    T-->>B: Best window: 10:15–11:45
    B->>W: Start wash 2
    Note over W: Washing... (90 min)
    B-->>U: 📱 "Wash 2 done! Transfer"
```

**What the blueprint handles:**

- **Price optimization**: Each cycle is scheduled at the cheapest available window
- **Pipeline mode** (optional): Next wash starts while the dryer runs, cutting total time significantly
- **Transfer reminders**: Notifications when each wash finishes
- **Automatic completion**: Toggle turns off when all loads are done
- **Cancellation**: Turn off the toggle at any time to stop the pipeline

**What you need:**

| Helper | Type | Settings |
|--------|------|----------|
| `input_boolean.laundry_day` | Toggle | Starts/stops laundry day |
| `input_number.laundry_loads` | Number | Min: 1, Max: 5, Step: 1 |

:::warning Experimental blueprints
These blueprints are **experimental and have not been validated** on real devices. Check the automation and watch its first runs before you rely on it.
:::

**Import:**

The pipeline switches appliances through smart plugs. For Home Connect appliances, use the [appliance blueprints](#appliance-blueprints-dishwasher-washing-machine-dryer).

| Variant | Control Method | Import |
|---------|---------------|--------|
| **Smart Plug** | Smart plug switches (any brand) | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjpawlowski%2Fhass.tibber_prices%2Fblob%2Fmain%2Fcustom_components%2Ftibber_prices%2Fblueprints%2Fautomation%2Ftibber_prices%2Flaundry_day_pipeline.yaml) |

**After importing:**

1. Create the two helpers (`input_boolean` + `input_number`)
2. Create an automation from the blueprint
3. Configure your appliances, program durations, and deadline
4. On laundry day: set the load count, turn on the toggle, and let the blueprint handle the rest

:::info Pipeline mode vs. sequential
**Without pipeline** (default): Each wash + dry cycle completes fully before the next one starts. Safe for all setups.

**With pipeline**: The next wash starts immediately after the dryer begins. This overlaps washer and dryer operation, saving roughly one dryer cycle per load. Only enable this when your **wash duration ≥ dryer duration** — otherwise the dryer from the previous load might still be running when the next dryer needs to start.

**Example with 3 loads** (wash 90 min, dry 60 min, 15 min transfer):
- Sequential: ~8h 45min
- Pipeline: ~6h 15min — saves 2.5 hours!
:::

:::caution About program durations
The blueprint uses **estimated durations** (not real-time appliance feedback). Set your durations based on typical program times and add a small buffer (~5 min). If your actual program finishes earlier or later, the timing will drift slightly — this is acceptable for price optimization purposes.
:::

### EV Charging: Cheapest 4 Hours Overnight

For EV charging, you usually don't need one contiguous block — the charger can pause and resume. `find_cheapest_hours` picks the cheapest individual intervals.

:::warning Experimental blueprint
This blueprint is **experimental and has not been validated** on real devices. Check the automation and watch its first runs before you rely on it.

It is not installed with the integration; import it here: [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjpawlowski%2Fhass.tibber_prices%2Fblob%2Fmain%2Fcustom_components%2Ftibber_prices%2Fblueprints%2Fautomation%2Ftibber_prices%2Fev_charging.yaml)
:::

**Prerequisite:** Create `input_datetime.ev_charge_start` helper. For multi-segment charging, see the note below.

<details>
<summary>Show YAML: EV Charging — Cheapest 4 Hours</summary>

```yaml
automation:
    - alias: "EV - Plan Cheapest Charging Overnight"
      trigger:
          - platform: time
            at: "18:00:00"
      condition:
          - condition: numeric_state
            entity_id: sensor.ev_battery_level
            below: 80
      action:
          - service: tibber_prices.find_cheapest_hours
            data:
                duration: "04:00:00"
                min_segment_duration: "00:30:00"
                search_start_time: "18:00:00"
                search_end_time: "07:00:00"
                search_end_day_offset: 1
            response_variable: result
          - if: "{{ result.intervals_found }}"
            then:
                # Store start of first segment as charging start
                - service: input_datetime.set_datetime
                  target:
                      entity_id: input_datetime.ev_charge_start
                  data:
                      datetime: "{{ result.schedule.segments[0].start }}"
                - service: notify.mobile_app
                  data:
                      title: "🔌 EV Charging Planned"
                      message: >
                          {{ result.schedule.segment_count }} charging sessions:
                          {% for seg in result.schedule.segments %}
                          • {{ seg.start | as_datetime | as_local | as_timestamp
                          | timestamp_custom('%H:%M') }}–{{ seg.end | as_datetime | as_local
                          | as_timestamp | timestamp_custom('%H:%M') }}
                          ({{ seg.price_mean | round(1) }} {{ result.price_unit }})
                          {% endfor %}
                          Savings vs. peak: {{ result.price_comparison.price_difference
                          | round(1) }} {{ result.price_unit }}
```

</details>

:::tip Simple alternative for EV charging
If your EV charger can't pause/resume or you prefer simplicity, use `find_cheapest_block` instead — it finds one contiguous window, just like the dishwasher example above.
:::

### Peak Price Warning: Know When NOT to Run Appliances

Get a morning warning about the most expensive period today:

<details>
<summary>Show YAML: Peak Price Warning</summary>

```yaml
automation:
    - alias: "Peak Price - Morning Warning"
      trigger:
          - platform: time
            at: "07:00:00"
      action:
          - service: tibber_prices.find_most_expensive_block
            data:
                duration: "02:00:00"
                search_scope: today
            response_variable: peak
          - if: "{{ peak.window_found }}"
            then:
                - service: notify.mobile_app
                  data:
                      title: "⚡ Expensive Period Today"
                      message: >
                          Avoid heavy loads between
                          {{ peak.window.start | as_datetime | as_local
                          | as_timestamp | timestamp_custom('%H:%M') }}
                          and {{ peak.window.end | as_datetime | as_local
                          | as_timestamp | timestamp_custom('%H:%M') }}.
                          Average price: {{ peak.window.price_mean | round(1) }}
                          {{ peak.price_unit }}
```

</details>

---

## Real-Time Optimization with Sensors

Use sensors for devices that run **continuously** and can **modulate** their power draw — like heat pumps that adjust target temperature, or home batteries that switch between charging and discharging.

### Heat Pump: Temperature Based on Price Level

The simplest real-time approach: adjust the heat pump target temperature based on the current price level.

:::warning Experimental blueprint
This blueprint is **experimental and has not been validated** on real devices. Check the automation and watch its first runs before you rely on it.

It is not installed with the integration; import it here: [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjpawlowski%2Fhass.tibber_prices%2Fblob%2Fmain%2Fcustom_components%2Ftibber_prices%2Fblueprints%2Fautomation%2Ftibber_prices%2Fheat_pump_price_level.yaml)
:::

<details>
<summary>Show YAML: Heat Pump — Price-Based Temperature</summary>

```yaml
automation:
    - alias: "Heat Pump - Adjust Temperature by Price"
      description: "Higher target when cheap, lower when expensive"
      mode: restart
      trigger:
          # Triggers every 15 minutes when the price level sensor updates
          - platform: state
            entity_id: sensor.<home_name>_current_price_level
      action:
          - variables:
              level: "{{ states('sensor.<home_name>_current_price_level') }}"
          - choose:
                - conditions: "{{ level == 'very_cheap' }}"
                  sequence:
                      - service: climate.set_temperature
                        target:
                            entity_id: climate.heat_pump
                        data:
                            temperature: 23
                - conditions: "{{ level == 'cheap' }}"
                  sequence:
                      - service: climate.set_temperature
                        target:
                            entity_id: climate.heat_pump
                        data:
                            temperature: 22
                - conditions: "{{ level in ['expensive', 'very_expensive'] }}"
                  sequence:
                      - service: climate.set_temperature
                        target:
                            entity_id: climate.heat_pump
                        data:
                            temperature: 19
            default:
                - service: climate.set_temperature
                  target:
                      entity_id: climate.heat_pump
                  data:
                      temperature: 20.5
```

</details>

### Heat Pump: Smart Boost with Trend Awareness

A more sophisticated approach: combine the best price period with the price level and the 1h outlook to **keep boosting while prices are cheap**, not just during the detected period.

:::warning Experimental blueprint
This blueprint is **experimental and has not been validated** on real devices. Check the automation and watch its first runs before you rely on it.

It is not installed with the integration; import it here: [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjpawlowski%2Fhass.tibber_prices%2Fblob%2Fmain%2Fcustom_components%2Ftibber_prices%2Fblueprints%2Fautomation%2Ftibber_prices%2Fheat_pump_smart_boost.yaml)
:::

**Why?** On [V-shaped price days](concepts.md#v-shaped-and-u-shaped-price-days), the Best Price Period may cover only 1–2 hours, but prices remain favorable for 4–6 hours. The boost waits while prices are still falling, because waiting is cheaper. From the bottom of the valley on it stores heat until prices are no longer cheap.

```mermaid
gantt
    title V-Shaped Price Day — Best Price Period vs Smart Boost
    dateFormat HH:mm
    axisFormat %H:%M

    section Price Level
    NORMAL              :done,    n1, 06:00, 2h
    CHEAP               :active,  c1, 08:00, 2h
    VERY CHEAP          :crit,    vc, 10:00, 2h
    CHEAP               :active,  c2, 12:00, 2h
    NORMAL              :done,    n2, 14:00, 2h
    EXPENSIVE           :         e1, 16:00, 2h

    section Detected
    Best Price Period   :crit,    bp, 10:00, 2h

    section This Automation
    Boost while cheap + not falling :active, goal, 10:00, 4h
```

<details>
<summary>Show YAML: Heat Pump — Smart Boost</summary>

```yaml
automation:
    - alias: "Heat Pump - Smart Boost"
      description: "Boost during the best price period and while the price is cheap and not falling"
      mode: restart
      trigger:
          - platform: state
            entity_id:
                - binary_sensor.<home_name>_best_price_period
                - sensor.<home_name>_current_price_level
                - sensor.<home_name>_price_outlook_1h
      action:
          # The sensors update one after the other; decide once all have their new value
          - delay:
                seconds: 5
          - if:
                - condition: or
                  conditions:
                      # Path 1: Inside a best price period
                      - condition: state
                        entity_id: binary_sensor.<home_name>_best_price_period
                        state: "on"
                      # Path 2: Price is cheap AND waiting would not make it cheaper
                      - condition: and
                        conditions:
                            - condition: state
                              entity_id: sensor.<home_name>_current_price_level
                              state: ["very_cheap", "cheap"]
                            - condition: template
                              value_template: >
                                  {{ state_attr('sensor.<home_name>_price_outlook_1h',
                                  'trend_value') | int(0) >= 0 }}
            then:
                - service: climate.set_temperature
                  target:
                      entity_id: climate.heat_pump
                  data:
                      temperature: 22
            else:
                - service: climate.set_temperature
                  target:
                      entity_id: climate.heat_pump
                  data:
                      temperature: 20.5
```

</details>

:::tip Why "rising" means "act now"
A common misconception: **"rising" does NOT mean "too late"**. The Price Outlook sensors compare your current price to the future average. `rising` means your current price is **lower** than the future average — so now is actually a good time to consume. See [Trend Sensors](sensors-trends.md#how-to-use-trend-sensors-for-decisions) for details.
:::

### Home Battery: Charge Cheap, Discharge Expensive

Use the best price period for charging and the peak price period for discharging:

:::warning Experimental blueprint
This blueprint is **experimental and has not been validated** on real devices. Check the automation and watch its first runs before you rely on it.

It is not installed with the integration; import it here: [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjpawlowski%2Fhass.tibber_prices%2Fblob%2Fmain%2Fcustom_components%2Ftibber_prices%2Fblueprints%2Fautomation%2Ftibber_prices%2Fhome_battery.yaml)
:::

<details>
<summary>Show YAML: Home Battery — Charge/Discharge Cycle</summary>

```yaml
automation:
    - alias: "Battery - Charge During Best Price"
      trigger:
          - platform: state
            entity_id: binary_sensor.<home_name>_best_price_period
            to: "on"
      condition:
          # Only if volatility makes it worthwhile
          - condition: template
            value_template: >
                {{ state_attr('binary_sensor.<home_name>_best_price_period',
                'volatility') != 'low' }}
          - condition: numeric_state
            entity_id: sensor.home_battery_soc
            below: 90
      action:
          - service: switch.turn_on
            target:
                entity_id: switch.battery_grid_charging

    - alias: "Battery - Discharge During Peak Price"
      trigger:
          - platform: state
            entity_id: binary_sensor.<home_name>_peak_price_period
            to: "on"
      condition:
          - condition: numeric_state
            entity_id: sensor.home_battery_soc
            above: 20
      action:
          - service: switch.turn_on
            target:
                entity_id: switch.battery_grid_discharge

    - alias: "Battery - Stop Charge/Discharge Outside Periods"
      trigger:
          - platform: state
            entity_id: binary_sensor.<home_name>_best_price_period
            to: "off"
          - platform: state
            entity_id: binary_sensor.<home_name>_peak_price_period
            to: "off"
      action:
          - service: switch.turn_off
            target:
                entity_id:
                    - switch.battery_grid_charging
                    - switch.battery_grid_discharge
```

</details>

### Water Heater: Pre-Heat Before the Cheapest Window Ends

Heat your water tank during the cheap window so it's ready when prices rise:

:::warning Experimental blueprint
This blueprint is **experimental and has not been validated** on real devices. Check the automation and watch its first runs before you rely on it.

It is not installed with the integration; import it here: [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjpawlowski%2Fhass.tibber_prices%2Fblob%2Fmain%2Fcustom_components%2Ftibber_prices%2Fblueprints%2Fautomation%2Ftibber_prices%2Fwater_heater.yaml)
:::

<details>
<summary>Show YAML: Water Heater — Pre-Heat During Cheap Prices</summary>

```yaml
automation:
    - alias: "Water Heater - Boost During Best Price"
      trigger:
          - platform: state
            entity_id: binary_sensor.<home_name>_best_price_period
            to: "on"
      action:
          - service: water_heater.set_temperature
            target:
                entity_id: water_heater.boiler
            data:
                temperature: 60

    - alias: "Water Heater - Return to Eco After Period"
      trigger:
          - platform: state
            entity_id: binary_sensor.<home_name>_best_price_period
            to: "off"
      action:
          - service: water_heater.set_temperature
            target:
                entity_id: water_heater.boiler
            data:
                temperature: 45
```

</details>

---

## Combining Sensors and Actions

The most powerful automations combine **planning with actions** and **real-time awareness with sensors**. Here are patterns for when you need both.

### Volatility-Aware Appliance Scheduling

Only schedule an appliance at a specific cheap time if price variations are meaningful. On days with flat prices, just run whenever convenient.

<details>
<summary>Show YAML: Volatility-Aware Dishwasher Scheduling</summary>

```yaml
automation:
    - alias: "Dishwasher - Smart Scheduling with Volatility Check"
      trigger:
          - platform: time
            at: "20:00:00"
      condition:
          - condition: state
            entity_id: switch.dishwasher_smart_plug
            state: "off"
      action:
          - variables:
              volatility: >
                  {{ state_attr('sensor.<home_name>_today_s_price_volatility',
                  'price_volatility') }}
          - choose:
                # Meaningful price variation → find the cheapest window
                - conditions: "{{ volatility != 'low' }}"
                  sequence:
                      - service: tibber_prices.find_cheapest_block
                        data:
                            duration: "02:00:00"
                            search_start_time: "22:00:00"
                            search_end_time: "06:00:00"
                            search_end_day_offset: 1
                        response_variable: result
                      - if: "{{ result.window_found }}"
                        then:
                            - service: input_datetime.set_datetime
                              target:
                                  entity_id: input_datetime.dishwasher_start
                              data:
                                  datetime: "{{ result.window.start }}"
                            - service: notify.mobile_app
                              data:
                                  message: >
                                      Dishwasher planned for
                                      {{ result.window.start | as_datetime | as_local
                                      | as_timestamp | timestamp_custom('%H:%M') }}
                                      (saving ~{{ result.price_comparison.price_difference
                                      | round(1) }} {{ result.price_unit }} vs. worst time).
            # Low volatility → prices are flat, just start at 22:00
            default:
                - service: input_datetime.set_datetime
                  target:
                      entity_id: input_datetime.dishwasher_start
                  data:
                      datetime: "{{ today_at('22:00') }}"
                - service: notify.mobile_app
                  data:
                      message: >
                          Prices are flat today — dishwasher starting at 22:00
                          (scheduling wouldn't save much).
```

</details>

### EV Charging: Action-Planned with Sensor Fallback

Plan overnight charging with `find_cheapest_hours`. If the plan fails or the EV arrives home late, fall back to sensor-based charging during any best price period.

<details>
<summary>Show YAML: EV Charging — Planned + Fallback</summary>

```yaml
automation:
    # Primary: Plan optimal charging when arriving home
    - alias: "EV - Plan Charging on Arrival"
      trigger:
          - platform: state
            entity_id: device_tracker.ev
            to: "home"
      condition:
          - condition: numeric_state
            entity_id: sensor.ev_battery_level
            below: 80
      action:
          - service: tibber_prices.find_cheapest_hours
            data:
                duration: "04:00:00"
                min_segment_duration: "00:30:00"
                search_start_offset_minutes: 0
                search_end_time: "07:00:00"
                search_end_day_offset: 1
            response_variable: plan
          - if: "{{ plan.intervals_found }}"
            then:
                # Store first segment start for the charger control automation
                - service: input_datetime.set_datetime
                  target:
                      entity_id: input_datetime.ev_charge_start
                  data:
                      datetime: "{{ plan.schedule.segments[0].start }}"
                - service: input_boolean.turn_on
                  target:
                      entity_id: input_boolean.ev_charging_planned

    # Fallback: Charge during any best price period if no plan exists
    - alias: "EV - Fallback Charging During Best Price"
      trigger:
          - platform: state
            entity_id: binary_sensor.<home_name>_best_price_period
            to: "on"
      condition:
          - condition: state
            entity_id: input_boolean.ev_charging_planned
            state: "off"
          - condition: numeric_state
            entity_id: sensor.ev_battery_level
            below: 80
          - condition: state
            entity_id: device_tracker.ev
            state: "home"
      action:
          - service: switch.turn_on
            target:
                entity_id: switch.ev_charger

    - alias: "EV - Stop Fallback Charging"
      trigger:
          - platform: state
            entity_id: binary_sensor.<home_name>_best_price_period
            to: "off"
      condition:
          - condition: state
            entity_id: input_boolean.ev_charging_planned
            state: "off"
      action:
          - service: switch.turn_off
            target:
                entity_id: switch.ev_charger
```

</details>

### Multi-Window Trend Strategy for Continuous Devices

Combine short-term and long-term outlook sensors for nuanced decisions. Useful for heat pumps and other devices where you want to decide: **boost now, wait for cheaper prices, or reduce consumption?**

| Short-term (1h) | Long-term (6h) | Interpretation | Action |
|---|---|---|---|
| `rising` | `rising` | Now is cheaper than the average of both windows | **Boost now** — waiting costs more on average |
| `falling` | `rising` | Brief dip coming, then up | **Wait** — a dip is imminent |
| any | `falling` | Cheaper hours ahead | **Reduce** — save energy for later |
| `stable` | `stable` | Flat prices, no urgency | **Normal** — no benefit to shifting |

<details>
<summary>Show YAML: Multi-Window Trend Strategy</summary>

```yaml
automation:
    - alias: "Heat Pump - Multi-Window Trend Boost"
      description: >
          Rising = current price is LOWER than future average = act now.
          Falling = current price is HIGHER than future average = wait.
      mode: restart
      trigger:
          - platform: state
            entity_id: sensor.<home_name>_price_outlook_1h
          - platform: state
            entity_id: sensor.<home_name>_price_outlook_6h
      condition:
          # Skip if best price period is active (separate automation handles that)
          - condition: state
            entity_id: binary_sensor.<home_name>_best_price_period
            state: "off"
      action:
          - variables:
              t1: "{{ state_attr('sensor.<home_name>_price_outlook_1h', 'trend_value') | int(0) }}"
              t6: "{{ state_attr('sensor.<home_name>_price_outlook_6h', 'trend_value') | int(0) }}"
          - choose:
                # Both rising → now is cheaper than the average ahead, boost NOW
                - conditions: "{{ t1 >= 1 and t6 >= 1 }}"
                  sequence:
                      - service: climate.set_temperature
                        target:
                            entity_id: climate.heat_pump
                        data:
                            temperature: 22
                # Short-term falling + long-term rising → brief dip, wait
                - conditions: "{{ t1 <= -1 and t6 >= 1 }}"
                  sequence:
                      - service: climate.set_temperature
                        target:
                            entity_id: climate.heat_pump
                        data:
                            temperature: 20
                # Long-term falling → cheaper hours ahead, reduce
                - conditions: "{{ t6 <= -1 }}"
                  sequence:
                      - service: climate.set_temperature
                        target:
                            entity_id: climate.heat_pump
                        data:
                            temperature: 19
            # Stable on both → maintain normal
            default:
                - service: climate.set_temperature
                  target:
                      entity_id: climate.heat_pump
                  data:
                      temperature: 20.5
```

</details>

---

## Volatility-Aware Automations

On days with **flat prices**, the "cheapest" and "most expensive" hours may differ by fractions of a cent. These patterns help you **avoid unnecessary actions** when price variations don't matter.

### Best Practice: Check Volatility Before Acting

<details>
<summary>Show YAML: EV Charging — Volatility + Absolute Price Check</summary>

```yaml
automation:
    - alias: "EV Charging - Smart Strategy"
      description: "Trust best price classification on volatile days, use absolute price on flat days"
      trigger:
          - platform: state
            entity_id: binary_sensor.<home_name>_best_price_period
            to: "on"
      condition:
          - condition: numeric_state
            entity_id: sensor.ev_battery_level
            below: 80
          # Strategy: Meaningful volatility OR genuinely cheap price
          - condition: or
            conditions:
                # Volatile day → trust the Best Price detection
                - condition: template
                  value_template: >
                      {{ state_attr('sensor.<home_name>_today_s_price_volatility',
                      'price_volatility') != 'low' }}
                # Flat day → charge if price is below absolute threshold
                - condition: numeric_state
                  entity_id: sensor.<home_name>_current_electricity_price
                  below: 0.18
      action:
          - service: switch.turn_on
            target:
                entity_id: switch.ev_charger
```

</details>

**Why this works:**

- On **volatile days**: Charges during detected best price periods (meaningful savings)
- On **flat days**: Charges whenever price drops below your personal threshold (e.g., 18 ct/kWh) — no point optimizing for 0.5 ct difference
- The `price_volatility` attribute is language-independent (values: `low`, `moderate`, `high`, `very_high`)

:::tip Simplest volatility check
You can also check the `volatility` attribute directly on the `best_price_period` binary sensor. This is especially useful for periods that span across midnight:

```yaml
condition:
    - condition: template
      value_template: >
          {{ state_attr('binary_sensor.<home_name>_best_price_period',
          'volatility') != 'low' }}
```
:::

### Using `min_distance_from_avg` in Scheduling Actions

The scheduling actions have a **built-in volatility check**: the `min_distance_from_avg` parameter. It ensures the found window is meaningfully cheaper (or more expensive) than average:

<details>
<summary>Show YAML: Scheduling with Minimum Distance</summary>

```yaml
automation:
    - alias: "Dishwasher - Only Schedule If Meaningful Savings"
      trigger:
          - platform: time
            at: "20:00:00"
      action:
          - service: tibber_prices.find_cheapest_block
            data:
                duration: "02:00:00"
                search_start_time: "22:00:00"
                search_end_time: "06:00:00"
                search_end_day_offset: 1
                min_distance_from_avg: 10.0
            response_variable: result
          - if: "{{ result.window_found }}"
            then:
                - service: input_datetime.set_datetime
                  target:
                      entity_id: input_datetime.dishwasher_start
                  data:
                      datetime: "{{ result.window.start }}"
            else:
                # Prices are too flat — no meaningful savings
                # Just set a convenient default time
                - service: input_datetime.set_datetime
                  target:
                      entity_id: input_datetime.dishwasher_start
                  data:
                      datetime: "{{ today_at('22:00') + timedelta(days=0) }}"
```

</details>

---

## Notification Patterns

### Daily Scheduling Summary

Send one notification with the full picture for the next day:

<details>
<summary>Show YAML: Daily Summary Notification</summary>

```yaml
automation:
    - alias: "Daily Price Summary"
      trigger:
          - platform: time
            at: "18:00:00"
      action:
          # Find cheapest and most expensive windows
          - service: tibber_prices.find_cheapest_block
            data:
                duration: "02:00:00"
                search_scope: remaining_today
            response_variable: cheap
          - service: tibber_prices.find_most_expensive_block
            data:
                duration: "02:00:00"
                search_scope: remaining_today
            response_variable: expensive
          - service: notify.mobile_app
            data:
                title: "⚡ Tonight's Price Summary"
                message: >
                    {% if cheap.window_found %}
                    Cheapest 2h: {{ cheap.window.start | as_datetime | as_local
                    | as_timestamp | timestamp_custom('%H:%M') }}–{{ cheap.window.end
                    | as_datetime | as_local | as_timestamp | timestamp_custom('%H:%M') }}
                    ({{ cheap.window.price_mean | round(1) }} {{ cheap.price_unit }})
                    {% endif %}
                    {% if expensive.window_found %}
                    Most expensive 2h: {{ expensive.window.start | as_datetime | as_local
                    | as_timestamp | timestamp_custom('%H:%M') }}–{{ expensive.window.end
                    | as_datetime | as_local | as_timestamp | timestamp_custom('%H:%M') }}
                    ({{ expensive.window.price_mean | round(1) }} {{ expensive.price_unit }})
                    {% endif %}
                    {% if cheap.window_found and expensive.window_found %}
                    Price spread: {{ (expensive.window.price_mean - cheap.window.price_mean)
                    | round(1) }} {{ cheap.price_unit }}
                    {% endif %}
```

</details>

### Notify When Best Price Period Starts

<details>
<summary>Show YAML: Cheap Window Notification</summary>

```yaml
automation:
    - alias: "Notify - Best Price Period Started"
      trigger:
          - platform: state
            entity_id: binary_sensor.<home_name>_best_price_period
            to: "on"
      action:
          - service: notify.mobile_app
            data:
                title: "⚡ Cheap Electricity Now!"
                message: >
                    Best price period started.
                    Price: {{ states('sensor.<home_name>_current_electricity_price') }}
                    {{ state_attr('sensor.<home_name>_current_electricity_price',
                    'unit_of_measurement') }}.
                    Duration: {{ state_attr('binary_sensor.<home_name>_best_price_period',
                    'duration_minutes') }} min.
                    Period avg: {{ state_attr('binary_sensor.<home_name>_best_price_period',
                    'price_mean') }}
                    {{ state_attr('sensor.<home_name>_current_electricity_price',
                    'unit_of_measurement') }}.
```

</details>

---

## Quick Reference

### When to Use Which Approach

| Scenario | Best approach | Why |
|----------|--------------|-----|
| Dishwasher tonight | `find_cheapest_block` | Fixed 2h runtime, needs exact start time |
| Washer → dryer (must be sequential) | `find_cheapest_schedule` | `sequential: true` + `gap_minutes` for guaranteed order |
| Dishwasher + dryer (independent) | `find_cheapest_schedule` | Multiple appliances, prevent overlap |
| EV charging by morning | `find_cheapest_hours` | Flexible, can split into segments |
| Heat pump all day | Sensors (current price level) | Continuous, adjusts every 15 min |
| Home battery | Sensors (best/peak period) | Reacts to detected cheap/expensive windows |
| Water heater boost | Sensors (best_price_period) | Simple on/off during cheap period |
| "Should I start the dryer now?" | `find_cheapest_block` with `remaining_today` | Ad-hoc: "Is there a cheaper time left today?" |
| Pool pump 4h daily | `find_cheapest_hours` | Flexible, doesn't need continuity |
| Seasonal heat pump tuning | Runtime override entities | Adjust flex/thresholds via automation |

### Sensor Combination Quick Reference

| What You Want | What to Check |
|---|---|
| **"Is it cheap right now?"** | `sensor.<home_name>_current_price_level` state (`very_cheap`, `cheap`) |
| **"Am I in a cheap/expensive period?"** | `binary_sensor.<home_name>_best_price_period` / `peak_price_period` state |
| **"Will prices go up or down?"** | Price Outlook sensor state (`rising`, `falling`, `stable`) |
| **"Is the price variation meaningful?"** | `price_volatility` attribute on volatility sensor (or `volatility` on period sensor) |
| **"When is the next cheap window?"** | `find_cheapest_block` with `search_scope: remaining_today` |
| **"Find the cheapest time for my 2h appliance"** | `find_cheapest_block` with `duration: "02:00:00"` |
| **"When should I NOT run my appliance?"** | `find_most_expensive_block` |

### Scheduling Actions — Choosing the Right One

| Your Situation | Action | Key Parameter |
|----------------|--------|---------------|
| One appliance, must run uninterrupted | `find_cheapest_block` | `duration` |
| One appliance, can pause/resume | `find_cheapest_hours` | `duration`, `min_segment_duration` |
| Multiple independent appliances, no overlap | `find_cheapest_schedule` | `tasks`, `gap_minutes` |
| Sequential chain (A must finish before B) | `find_cheapest_schedule` | `sequential: true`, `gap_minutes` |
| Find the worst time (avoid it) | `find_most_expensive_block` | `duration` |

**→ [Scheduling Actions — Full Guide](scheduling-actions.md)** for all parameters, response formats, and advanced options (power profiles, relaxation, outlier smoothing).

---

## Charts & Visualizations

> **Looking for a price chart?** See the integration's own **[Chart Card](dashboard-cards.md#chart-card)**.
