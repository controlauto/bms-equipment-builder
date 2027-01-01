# Changelog

## 1.26.1

- SolaHD setup writes only Builder-owned shared packages. The panel displays copyable YAML
  includes and manual Ethernet instructions without changing or backing up the device YAML.
- SolaHD and APC Smart-UPS generated views escape live state text, units, BACnet labels, and
  alarm names in rendered HTML. Existing generated dashboards retain their prior cards; review
  and regenerate affected pages separately.
- Regression tests cover unchanged device files for Wi-Fi and Ethernet and HTML text escaping.

## 1.26.0

- **Lighter APC Smart-UPS page.** The trend charts load only when **Show charts** is selected, so
  the page opens sooner on tablets and phones.
- The power flow animation moves in steps, and the status cards are drawn again only when their own
  UPS changes instead of on every change in Home Assistant. The time since the last reading keeps
  counting when the UPS stops answering.
- Pages created before keep their cards until they are generated again.
- **Isometric dual deck unit:** the hot and cold deck coils and their headers are drawn inside their
  ducts. They were drawn over the duct roof, with pipes hanging below.

## 1.25.1

- **Isometric air handler: the return fan is inside the return duct.** It was drawn in a deeper box
  hanging below the duct on two posts. It now stands on the duct floor, sized to the duct.

## 1.25.0

- **New template: UPS · APC Smart-UPS (BACnet).** A UPS with an APC network card gets its own
  operator page: live power diagram, measurements, battery and outlets, trends, settings and
  events. Before, it had to use the general alarm template, whose page is made for pumps and fans.
- **Settings follow what Home Assistant can write.** A UPS without writable entities shows the same
  rows read-only. UPS on/off, outlet switching and battery test are not on the page.
- **Missing data is shown as missing.** The page shows a dash, never "OFF" or "Good", when the UPS
  has no data.
- **Buttons of another unit are left out.** Two machines of the same model with similar entity
  names no longer get each other's buttons on their pages.

## 1.24.2

- Restoring archived equipment or re-creating deleted equipment from revision history
  recreates its Home Assistant device and entities without reloading the integration.
- Reused drawing SVG and CSS processing runs in Home Assistant's executor instead of
  blocking the event loop during equipment and system previews.
- Dashboard confirmation dialogs disclose whether operable controls can be included.
- Installation instructions lead with Marketplace (HACS) search and retain the custom
  repository fallback until catalog inclusion.

## 1.24.1

- **UPS temperature unit.** The UPS page shows the unit Home Assistant uses (°F on a US system).
  Before, the page always wrote °C next to the value, which was wrong when Home Assistant converts
  the reading to °F.

## 1.24.0

- **New UPS from an ESP32 (SolaHD SDU500 over USB).** Add an ESP32-S3 to ESPHome by Wi-Fi or
  Ethernet, then choose *+ New › UPS* and the device. The panel shows the code it will add, saves a
  backup, and leaves the install to ESPHome. Once the device is connected, it maps all 22 points
  and creates the operator page: live diagram, measurements, power quality, trends and settings.
- **One firmware for every unit.** All UPS devices include the same shared file, so a correction
  is made once and reaches each unit with its next install.
- **Settings stay guarded.** Transfer voltages, low battery limit and audible alarm are changed one
  at a time: select, stage, arm 30 s, apply and verify. There is no power or battery test command.
- **Only an empty ESP32-S3 is accepted.** A device that already has its own program is never
  changed. Keys, passwords and network names are hidden in the preview.
- **Ethernet** for the Waveshare ESP32-S3-ETH board.

## 1.23.1

- **Return fan.** It has its own fan section in the return duct, close to the size of the supply
  fan, instead of a small copy inside the duct.
- **Heat exchanger flow.** The water is animated along the whole circuit: header, the branch of
  each running pump, exchanger heads, tubes and supply. With two pumps, parts of it were hidden.
- **Water colours.** Return water is blue and supply water is red, with the change seen along the
  tubes. Supply is red only when it is warmer than the return. A pipe with a stopped pump or a
  shut valve is grey, and so is water with no temperature.
- **Steam and condensate.** Steam is amber with quick dashes, condensate moves slowly, and an open
  valve and the shell light up. The condensate pipe goes through the floor, not over it.
- **Air colours.** Each stretch of air takes the colour of its own temperature, from blue to
  orange. Where no sensor tells, it is white.
- **Coils** stay dim until their valve opens. **Pumps** have a run light.
- Long values get smaller letters instead of leaving their box.

## 1.23.0

- **The isometric drawing follows each machine.** Coils, dampers, return fan, exhaust damper and
  sensors are drawn only when their point is mapped. Before, every unit got the same drawing with
  the parts of its template.
- **Dual deck units.** A unit with a hot deck and a cold deck valve gets its own drawing: mixing,
  filter, preheat coil, supply fan, then the hot deck above the cold deck.
- **Spill / exhaust air.** The return duct runs straight to the discharge, with its damper, linkage
  and actuator, and the return air drops to the mixing box through a tee.
- **Heat exchangers have an isometric drawing** with the pumps and valves they have: one or two
  pumps, one or two valves, steam with condensate trap or a water primary.
- Run proofs that the controller reports as 0 and 1 are understood by the drawing.
- **Isometric drawing.** The air handling unit is longer and better proportioned, and the whole
  drawing fits on the screen. Values are larger and easier to read. On narrow cards they move
  below the drawing sooner.

## 1.22.0

- **New workbench.** The panel is now one page with a permanent equipment tree, like BAS Wire
  Sheet: grouped by family, with a filter, a status dot and the mapped points of each unit.
  - Each equipment has sections: Overview, Points, Drawing, Live values, Checks, Dashboard &
    files, Details. Overview says what is left to do and takes you to the next step.
  - Points shows live value and state in one list, with filters. The entity picker searches by
    name and shows each value before you choose it; sure matches connect together.
  - *This equipment does not have it* takes a point out of the count from the panel.
  - New equipment is a two-step guide that proposes the ID.
  - Undo and redo, a Back button that returns to the previous place, quick find and shortcuts.
  - Leaving an equipment with unsaved changes asks first, and they survive a visit to another
    Home Assistant page in the same browser tab.
  - Typing no longer loses focus or scroll position. Phones get a drawer and a point sheet.
- **Two drawings for air handling units.** Generated pages offer the P&ID and a new isometric
  cutaway behind a *P&ID / Isometric* selector. Only the drawing changes; the rest of the page
  stays. Each browser remembers its choice per machine, and `?pid=isometric` or `?pid=pid` in
  the address fixes one on a wall display. The option *Machine drawing* picks both, the P&ID
  only or the isometric only. Existing dashboards change only when they are created again.
- The isometric drawing fits a 1080p screen, lists its values under the drawing on phones, names
  each active alarm, shows the machine's own status, marks in amber every output that is not in
  Auto (the supply fan included), and shows when the economizer is active. Air and wheel move
  only with the fan proof on. It is read only.
- The drawing cards ship with the integration and load by themselves: no dashboard resource to
  add and nothing downloaded from outside.
- New point for units with heating: *Air temperature after preheat coil*. When it is mapped,
  both drawings place the heating coil in the outdoor air stream, and the mixed air check
  compares with the preheated air instead of the outdoor air. Mapping coverage of existing units
  counts the new point; mark it n/a when the unit has no such sensor.
- P&ID symbols with an output override now follow the output while it is not in Auto. The
  drawing usually shows the program's command or loop output (fan enable, valve PID output),
  which does not change when the output is forced in the controller, so a fan in Manual ON
  never turned and a valve in Manual showed the Auto value. Generated rules now show the
  output's real value (from its Auto/Manual sensor) while it is Manual / HAND / OFF; proof,
  current, fault and alarm entities stay real feedback, so a pump or fan still turns only
  with proof. A link may list its feedback entities (`feedback`) when names do not tell.

## 1.21.0

- **Output overrides on the P&ID.** With BAS Wire Sheet 0.13.0 managing a controller's outputs,
  generated pages make each output's symbol a 3-second press-and-hold: Auto, Manual ON / OFF or
  Manual at a value, with confirmation; the symbol shows MAN / HAND / OFF while not in Auto.
  BAS Wire Sheet writes and checks every change. Placed only with *Operable controls in
  generated dashboards* on and the machine not locked, and only on drawing rules that show
  exactly the output (its own entity, or the drawing entities linked to it in the new
  `output_overrides` record field, which may also name the symbols).
- The dashboard preview returns `overrides`: the holds it places and the controller's outputs
  waiting for a confirmed link.
- An output can be excluded on purpose: `{"mode_entity": ..., "off": true, "reason": ...}` in `output_overrides`. It never gets the hold, not even through the same-entity rule (use it when Home Assistant itself writes that output, so a Manual in the controller would not hold).

## 1.20.6

- The outdoor air reset curve is drawn for reset helpers named in either word order
  ("OAT Reset Low" or "Reset OAT Low", "Maximum Supply Setpoint" or "Reset SP Max") and when
  the supply setpoint is a `number` / `input_number` instead of a sensor. Before, such an
  equipment page showed no curve at all.
- An "OAT Reset Enable" toggle is recognised as the curve's auto/manual switch, and
  "OAT ON" / "OAT OFF" settings are drawn as the heating enable / disable lines.

## 1.20.5

- Replaces the 1.20.4 column packing, which left large gaps with real, uneven lists (23 / 4 / 4
  values). Process & pumps is now one card and Engineering adjustments one grid: each group
  starts on a full-width label and its values / adjustments fill complete rows left to right.
- Labels drop a controller tag before the equipment name ("T3BB HX302 Kp" -> "Kp",
  "DA HX-404 Supply Water Temp" -> "Supply Water Temp").

## 1.20.4

- Process & pumps and Engineering adjustments are packed in balanced columns, each card at
  its own height: a short list (one outdoor value, one setpoint) no longer stretches to the
  height of its longest neighbour and leaves a block of empty space.
- Compact lists: 15 px card titles and tight rows in Process & pumps, Active conditions and
  Configuration (were the default 24 px titles and spaced rows).

## 1.20.3

- The pending stepper value is kept until the device reports it, for up to 45 s counted
  from when the write call returns (was 20 s from the send). A slow controller (a Modbus
  struct write plus read-back took 21 s on a busy bus) no longer shows the old value
  again before confirming, and further presses keep counting from the pending value.

## 1.20.2

- Fix (1.20.1 regression): the − / + steppers were nested button-cards with a JavaScript
  tap action, but button-card evaluates every `[[[ ]]]` template inside a nested card's
  config when the parent card renders. The step code therefore ran on each render (writing
  the current value again and raising "sending" toasts) and did nothing on a real press.
  The buttons are now HTML rendered by the control card itself, with a click handler.
- The pending target is shown dimmed in the control card ("135 °F …") until the entity
  reports it (or for 20 s) instead of toasts; only a failed write raises a toast.
- Tapping elsewhere on a number control does nothing (no more-info dialog over it).

## 1.20.1

- Operator steppers (− / +) now add up fast presses in the browser and send one value after a
  1.2 s pause, with a toast showing the target ("→ 125 °F (sending…)", then "sent"). Before,
  every press sent its own write computed from the last reported value, so on controllers that
  write slowly (Modbus point writes take a few seconds) quick presses did not add up and queued
  writes landed late, making the value appear to jump back.

## 1.20.0

- **Not applicable points.** A record can list points the equipment does not have (no return fan, constant-speed fan, no exhaust damper…) with a reason for each: `not_applicable: {POINT: reason}`. They leave the coverage totals instead of counting as missing, are not reported as unbound, and appear as *n/a: reason* in the point map. A point cannot be both mapped and not applicable; a reason is required.
- Safety coverage counts only applicable safeties and lists the not-applicable ones separately, so a gap that still needs instrumentation stays visible.
- `patch` accepts `not_applicable` (`null` clears a point).

## 1.19.6

- New option *Link generated pages to the existing view* (on by default). Turn it off when the generated machine pages replace the hand-made views: the *Original view* button and link are left out of every page generated afterwards. The hand-made drawing is still reused.

## 1.19.5

- Fixed: adjustable numbers in *Operator controls* (setpoints, lead pump, manual valve) could render as three narrow cells with a cut-off name ("Ma…", "Lea…"). Each is now one card holding "− value +" in its own grid, without a nested grid or card-mod, so the layout cannot collapse.
- Machine pages start with **Back** instead of *Home*: it returns to the page that opened the machine (a building overview, a system page, a floor plan), or to the start page when there is none.

## 1.19.4

- Fixed: steady readings were flagged *stale* ("No update for … min"). Many integrations (ESPHome, MQTT, Zigbee, templates) only send a value when it changes, so a damper parked at 0 % or a constant outdoor temperature is not a dead point. A point is now stale only when its **device** has been silent for the stale window (any of the device's entities reporting counts as a heartbeat); the message then reads "No update from its device for … min".
- Points without a device from a push integration are no longer judged by age; their own *unavailable* state and the frozen-sensor rule still catch failures. Polling or unknown sources keep the per-entity check.

## 1.19.3

- Fixed: the panel could stay on "Waiting for the Home Assistant connection." with no Retry. Home Assistant can hand the session to the panel element before the panel module has registered it; the panel now picks it up.
- The panel loads the template catalog, then the inventory, once; each step has a time limit, a failure names the step and offers Retry without reloading Home Assistant, and a late answer of an earlier attempt is ignored. Activity and systems load afterwards and never hide the inventory.

## 1.19.2

- System dashboards in the same style as the machine pages: the overview has navigation to every member, a banner with each member's health and key values (and a pill while any member has findings), the animated overview drawing and the confirmed connections.
- Each member tab of a system is now the member's full machine page (operator controls, lists, trends, engineering, alarms, configuration) with a link back to the system.

## 1.19.1

- Enhanced pages reuse the machine's own drawing: when an existing view already shows the equipment with a floorplan card (and the drawing passes the reuse checks), the page embeds that same card with its live rules and styling instead of the generated P&ID. Native pages keep core cards only.

## 1.19.0

Machine pages laid out like a hand-made operator view.

- New page layout: navigation, status banner (alarm pill, offline and manual-mode states, mode chips, key values), P&ID, operator controls, process & pumps lists, 24-hour trends, engineering adjustments, outdoor reset curve, alarms and configuration.
- Engineering groups named the way operators know them: *Supply setpoint*, *Steam valve control*, *Pump rotation*, *Heating enable and limits*, *Sensor diagnostics*, *Transducers & CTs*. Protected settings stay in their group, read only, with a lock.
- *Process & pumps* are compact lists (*Process*, *Pumps*, *Outdoor reset / OAT link*). Read-only values that only repeat an adjustable one (for example *Min Supply SP* beside *Minimum Supply Setpoint*) are shown once, with the control.
- Trends grouped the way they are compared: temperature (supply, return, outdoor air, setpoint), valve demand (with its manual value), pumps (run feedbacks) and pressure.
- Editable fields are coloured by group (setpoint purple, valve amber, pumps blue, limits red); monitored values are neutral.
- Alarms: all conditions, a 72 h logbook of alarm and status changes, and the reset button (operable pages only, with confirmation).
- New option *Dashboard style*: auto (default), native or enhanced. Enhanced uses button-card and card-mod when installed; native uses core cards only.
- Rows are always full: card rows wrap and grow, charts keep equal sizes.

## 1.18.1

- Each entity appears once per page: a setpoint or command shown in *Operator controls* is not repeated in *Process & pumps*.
- Trend lines only on sensors that report a unit; Home Assistant draws none for unit-less sensors (status codes, flags), which left an empty band in their tiles.

## 1.18.0

No unused space on machine pages.

- Tile rows are always full: complete rows share one grid and the last, shorter row gets its own grid whose tiles take the whole width (phone, tablet and desktop).
- Tiles with a trend line and tiles without one are laid out in separate rows, so no tile carries an empty band; trend lines are added only to sensors, the only entities Home Assistant draws them for.
- The P&ID is only as tall as its content (measured from everything drawn), so there is no empty band above the legend; the *Other points* strip follows the drawing.
- Alarm history is a compact 72 h timeline (one row per condition) instead of a fixed-height logbook box.
- Configuration: the equipment identity is one wide row with the notes in the same card; the controller shows only the fields that are set.

## 1.17.0

One page per machine, like the hand-made BMS views.

- An equipment dashboard is now a single view: header, animated P&ID, active alarms (only while one is on), **Operator controls** (setpoints, commands, modes & manual values), **Process & pumps** (point tiles, status, more process values), **24-hour trends** (graphs by unit in a two-column grid), **Engineering adjustments** (setting groups, protected settings, sensor diagnostics), **Alarms** (all conditions, action buttons when operable, 72 h history) and **Configuration** (identity, notes, point map, checklist, sequence). The separate Alarms, Settings, Trends and Configuration tabs of 1.16.0 are gone.
- The option is now named *Operable controls in generated dashboards* (same key, same safety rules): without it the whole page is read only.
- The Grafana link and a link to the machine's existing view (`dashboard_url`) sit in the header.

## 1.16.0

Complete equipment dashboards from the curated monitor entities of each record.

Records already carry `monitor_entities` ({entity_id, label, category}) curated by the engineer. Generated dashboards now use them, placing each entity by what it is (domain, device class), then by its name; the category is a hint.

- **Monitoring**: after the P&ID and the point tiles, *Active alarms* (shown only while a condition is on), *Status* and *More process values* (with 12 h trend lines). Controls never appear here.
- **Alarms** tab (when the equipment has alarm conditions): conditions active now, all conditions, and a 72 h logbook of alarms and status. When the Settings option is on, the equipment's own action buttons (for example *Reset alarms*) are offered with a confirmation; they are found by the entity-ID prefix most of the equipment's entities share.
- **Settings** tab, always present: template setpoints and commands, *Operator controls* (on/off and mode switches, selects, manual values, lead selection) and engineering groups (*Setpoints & reset*, *Valve & PID*, *Pumps & rotation*, *Fans & dampers*, *Enable & schedules*, *Sensors & transducers*), *Protected settings* and *Sensor diagnostics*. Read only unless the integration option *Settings tab in generated dashboards* is on (and the equipment is not locked). Limits, trips, alarm thresholds, interlocks, safeties and auto resets are protected: always read only. A control already shown as a template point is not repeated.
- **Trends** tab: 24 h graphs grouped by unit (temperatures, valves/dampers/outputs, currents, pressures, speeds) and run/command states; with the new option *Grafana app panel*, a link to the Grafana app and the dashboard `bms-<equipment id>`.
- Short names: the equipment name prefix is dropped from labels (*HX-1 Valve Kp* → *Valve Kp*).

## 1.15.0

Unmapped points are hidden automatically on generated dashboards.

- P&ID: a point that is not mapped no longer gets a value box with *Unmapped*, and its instrument bubble (TT, PDT, TSH…) and signal line are not drawn. Process equipment (pumps, fans, coils, dampers, valves) is still drawn. Unmapped points are no longer listed in the *Other points* strip either.
- Monitoring tab: the *Unmapped* note is gone; only mapped points get a tile.
- The Configuration tab still lists every template point, mapped or not, with *unmapped* marked, and P&ID reviews (panel, `dashboard_plan`, MCP) still report each unmapped point. Mapping a point and regenerating the dashboard shows it again.

## 1.14.1

Text no longer spills out of value boxes and tiles, from phone to wide desktop.

- P&ID and system values: the label font follows the card width (sidebar included) instead of the screen width, so the longest state (*Not running*, *Unavailable*) stays inside its box on tablet and desktop. Phones show the animated drawing without value labels, which would be unreadable at that size; every value is in the tiles under it.
- Tiles use the drawing's short labels (*Supply temp* instead of *Supply water temperature*) and adapt their columns to the screen: 4 / 3 / 2 for monitoring, 3 / 2 / 1 for settings.
- A test checks, with the measured width of *Not running* in Home Assistant's font, that it fits every value box of every template at tablet and desktop widths.

## 1.14.0

Generated animations everywhere, compact trends, an opt-in Settings tab and a full Configuration page.

- **Animated equipment** (generated from the template, no setup): pump impellers and fan wheels turn while their run proof is on; cooling-tower propellers sweep; a fault blinks. Dampers show their blades partly open (10–60 %) or open (60 % and above) from their position point; valves turn amber while modulating and green when fully open; coils glow while their valve is open; safety instruments (high temperature, freeze, high static) pulse red while tripped.
- **Spill damper**: every AHU template with an outdoor air damper now has `EA_DAMPER` (exhaust / spill air damper), drawn on the exhaust duct. AHU templates also get `SAT_SP` (supply air temperature target) and, with an outdoor air damper, `MIN_OA_SP` (minimum outdoor air position). Existing records simply show them as unmapped until mapped.
- **Compact trends**: the monitoring tab no longer stacks large history graphs; every mapped point is a tile, and analog points carry a 12 h trend line. Monitoring tiles never operate anything (no toggle on the icon).
- **Settings tab (opt-in)**: integration option *Settings tab in generated dashboards*. When on, generated dashboards get a Settings tab with the animated P&ID and numeric boxes (+/−, no sliders), toggles and selects for mapped setpoints and commands whose entity Home Assistant can write (`number`, `input_number`, `switch`, `input_boolean`, `select`, `input_select`). Safety and interlock points are never operable; equipment listed in *Equipment locked* (for example commissioning pending) is shown read only. Off by default.
- **Configuration page** replaces the reference tab: equipment identity, controller and revision, the full point map (tag, role, unit, entity, unit verified, live value), the commissioning checklist with results and evidence, notes and the sequence of operation.

## 1.13.1

- System views: value labels inside equipment boxes are no longer cut to 24 characters (two different points could show the same label, such as a temperature and its setpoint); values are right-aligned in the box.

## 1.13.0

Moving flow on generated P&IDs and live values on system views. Dashboards stay monitoring only.

- **Flow animation**: water, steam, condensate and air move along their pipes and ducts, in flow direction, only while something proves the flow:
  - water in a pump branch and in the common loop: the mapped run proof of a pump (any running pump moves the common loop);
  - air in an AHU: the supply fan proof (return air: return fan or supply fan proof);
  - steam or primary medium and coil water: valve position feedback above zero, else the valve command.
  Nothing moves from an unmapped point or from a pump or fan command. The flow passes behind valves, coils, dampers, filters, machines and instruments. Each flow is a conditional layer with a plain CSS-animated SVG (no script).
- **AHU drawing**: hot-water and chilled-water piping into the heating and cooling coils through their control valves; return fan, occupancy and return-air boxes moved so no value box covers a symbol or the title.
- **System views**: each equipment box shows up to four live values (trend points first); connection lines move with the pumps (or fans) of the loop they belong to; the connection list uses equipment names and port labels instead of internal IDs.
- A test checks that no value box overlaps another box or a machine on any of the 26 templates.

## 1.12.0

Administrative commands for MCP clients and other tools. Everything stays `require_admin`, nothing commands equipment, and no command starts timers or polling.

- `info`: version and the read/write classification of every command (`read_commands`, `write_commands`).
- `list`: optional `query` (ID, name, location, template) and `include_archived`.
- `patch`: can now archive or restore (`archived`) and edit checklist results and evidence (`checks`), with the same revision check as every save. The activity trail records *archived* and *restored*.
- `points_status`: each template point with its kind (command or feedback) and status: `ok`, `unmapped`, `missing` (entity does not exist), `unavailable`, plus a `zero` flag for a valid 0.
- `capture_evidence`: stores a live snapshot of the bound points as checklist evidence, revision-checked; the result is unchanged.
- `dashboard_plan`: the exact dashboard that would be created for an equipment or a system, and whether its path already exists. The caller creates new paths only, with Home Assistant's own lovelace commands; existing dashboards are never overwritten.
- `diagnostics`: the integration diagnostics through WebSocket.
- `dashboard_preview` and `system_preview` share their builders with `dashboard_plan`; their replies are unchanged.
## 1.10.2

- Faster refresh: the map of bound entities and of bindings shared between equipment is built once and reused until the inventory changes (every save, delete, import or reload replaces it). Live states are still read on every refresh, so P&IDs, diagnostics, alarms and trends are unchanged.
- The live context only looks up the entities that are bound to equipment (plus the points of the draft being edited) instead of every entity in Home Assistant.
- Diagnostics report `performance.last_successful_refresh_ms` and `performance.unique_bound_entities`.

## 1.10.1

- **Detailed equipment artwork** in generated P&IDs:
  - pumps: end-suction pump on a baseplate with volute, impeller window, bolted flanges, bearing frame, coupling guard and TEFC motor with fins, terminal box and fan cover;
  - fans: centrifugal fan with scroll housing, wheel, belt drive and spring isolators; cooling towers get an axial fan stack;
  - heat exchangers: shell-and-tube with channel heads, girth flanges, saddles, nozzles and a cut-away of tubes and baffles.
- Pump branches show an isolation valve on the suction and a check valve on the discharge. Steam enters the top shell nozzle through the control valve, and condensate leaves the bottom nozzle through the trap.
- **Run and fault looks**: while a mapped run proof is on, the pump or fan is redrawn in green; while a mapped fault is on, in red. This uses a native conditional image, so a command alone never turns a symbol green.
- Subtle drawing grid, as in hand-made BMS drawings.

## 1.10.0

- **P&ID view per equipment** for all 26 templates. The drawing follows the template's own
  points: a cooling-only AHU shows only its cooling coil, a water-to-water heat exchanger two
  water circuits, a duplex station two pumps in parallel, a steam heat exchanger its control
  valve on the steam line and a trap on the condensate. Each value sits next to its symbol;
  points without a symbol go to an "Other points" strip. Trends are under the drawing, then the
  point list.
- Live values are Home Assistant state labels, so **Unmapped** (drawn), **Unavailable** and a
  valid **0** stay distinct. Valve command and measured position are separate values. A pump or
  fan is marked running only from a mapped run proof, never from its command.
- **Reuses an existing drawing** when another view already shows the equipment with a local SVG
  (`/local/...`, floorplan card). A value is placed only where that view binds a drawing element
  to exactly the point's entity. Elements shared by several entities are offered for review in
  the preview and placed only when the administrator ticks them. Everything else is listed
  under the drawing. The dashboard links to the original view. The drawing is sanitised (no
  scripts, event handlers, external references or imports) and stays inside Home Assistant.
- **System views**: select two or more saved equipment in Equipment Manager, order them, preview
  the composition and create one dashboard with an overview tab and one tab per equipment. It
  works with equipment of the same template or of different families.
  - Connections are drawn only when the administrator picks both ports and confirms the link;
    until then the equipment is shown grouped.
  - Ports carry a medium (water, hot water, chilled water, condenser water, steam, condensate,
    air, signal); an outlet must join an inlet of the same medium.
  - Systems are kept in their own store (`bms_equipment_builder.systems`); equipment records
    and their revisions are unchanged.
- Generated dashboards stay monitoring only: native cards, no service calls, toggles, setpoint
  writes or JavaScript. Taps open more-info only for sensors and binary sensors. New dashboards
  only, after explicit confirmation; existing dashboards are never overwritten.
- New WebSocket commands: `systems`, `system_save`, `system_delete`, `system_preview`;
  `dashboard_preview` returns the P&ID review and accepts `accepted` and `generic`.

## 1.9.0

- **Adjustable diagnostic thresholds** (Settings → Devices & services → BMS Equipment Builder →
  Configure): stale after, frozen temperature, settle time, heat exchanger warm-up, short-cycling
  starts, oscillation reversals/window/swing, and the HX capacity and overheat bands. Changes apply
  at once (history rules included) without a restart; defaults are the previous fixed values.
  Finding texts state the configured times. The current thresholds appear in *Download
  diagnostics*.
- **Report and points schedule in your language**: the HTML report and the CSV follow the Home
  Assistant user language (English or Spanish), including findings, point labels, roles, statuses
  and activity. Equipment names, entity IDs, values and units are never translated.
- **BAS Wire Sheet monitoring sheet** per equipment (*BAS sheet* button): one row per bound point
  with Entity Input → Status Display, a Data Freshness check on analog readings (using the stale
  threshold) and a critical Alarm on independent safety statuses. It is validated by BAS Wire Sheet
  and saved as a draft (`mon_<equipment id>`, updated in place with a version check); it is not
  started. The sheet can only read, check and display: no block can write or command.
- Activity entries (created, updated, duplicated, reverted, units verified) are translated in the
  panel.

## 1.8.0

- Spanish as a second language for the whole panel: navigation, editor, review, diagnostics,
  suggestions, history, notices and modals, plus template names, point labels, sequences of
  operation, commissioning tests and logic blocks. Live diagnostic titles and review messages are
  translated with their point names. The language follows the Home Assistant user language
  (Spanish when it starts with `es`); English stays the default.
- Translations live in `frontend/i18n.js` and are applied to the rendered panel, so new languages
  can be added without touching the panel code.

## 1.7.0

- History-based diagnostics from the Home Assistant recorder (every 15 minutes; quiet without the
  recorder): **short cycling** (6+ starts of a pump, fan, drive, chiller or boiler in an hour) and
  **loop oscillation** (6+ reversals of at least 5 % on a valve, damper or speed command in 30
  minutes).
- **Frozen sensor** (info): a feedback temperature unchanged for 12 hours.
- **Recurring finding** (info): the same finding appeared 3+ times in 24 hours.
- **Equipment report**: one-click standalone HTML (health, diagnostics, coverage, points with live
  values and unit checks, commissioning checklist, sequence, recent changes), printable.
- **Live commissioning evidence**: *Capture live evidence* fills a checklist row with a timestamped
  snapshot of the equipment's bound points; the engineer still sets the result and saves.
- Suggestions also consider the entities listed in the equipment's monitoring, and may offer an
  outdoor-air sensor already shared by other equipment for OAT.

## 1.6.0

Community release: everything the Builder knows is now available across Home Assistant.

- Native devices: one Home Assistant device per active equipment with Health (ok/info/warning/
  critical), Problem, Findings, Mapping coverage and Safety coverage entities. They update when a
  bound point changes (debounced) and every minute; archived or deleted equipment is removed.
- Events `bms_equipment_builder_finding` and `bms_equipment_builder_finding_cleared` for
  automations, notifications and work-order integrations.
- The entities can be used directly in BAS Wire Sheet, dashboards, Node-RED and templates.
- Spanish translation; entity names and states are translated.
- Community: MIT license, generic README with examples, contributing guide, issue templates, and
  hassfest + HACS validation in CI.

## 1.5.2

- `patch` WebSocket command: partial, revision-checked update of one equipment (bindings per point,
  controller, location, notes, lifecycle). Fields not mentioned are kept.
- `verify_units` WebSocket command: marks `unit_verified` only where the live entity unit equals the
  template unit, decided by the server from live states; recorded in the activity trail.

## 1.5.1

Suggestion engine tuned on the first production run:

- Measured analog values are only suggested from `sensor` entities; `number` entities are
  writable settings.
- Commands are never suggested from settings such as manual, maximum, minimum or limit values.
- HA alarm-panel entities are not offered as independent safety devices, and other alarm signals
  for safety points are marked for review instead of confident.

## 1.5.0

- Live diagnostics (FDD): read-only engineering rules over each equipment's bound points, shown as
  badges in the list, a Diagnostics view per equipment and in Review & Export. Rules: safety status
  active (critical), physically implausible readings (for example -40 °F open sensors), reviewed
  alarm limits exceeded, command without run proof and proof without command (persisting over
  2 minutes), proof without motor current and current without proof, heat exchanger not reaching
  setpoint with the valve fully open after a 20-minute warm-up, supply well above setpoint with the
  valve open, return warmer than supply with flow, both lead/lag pumps running, and AHU mixed air
  outside the outdoor/return range with airflow. Process rules are muted while a sensor is faulty.
- Safety coverage: how many independent safety statuses each template expects and which are not
  mapped yet.
- Smarter suggestions: equipment is recognised by ID, name and controller reference in both the
  entity ID and the friendly name, variant suffixes such as HX75T are accepted, aliases cover
  common BMS naming, and each candidate explains its evidence. *Smart suggestions* scans the whole
  inventory at once; nothing is applied until the equipment is reviewed and saved.
- Diagnostics download adds finding counts by rule and safety coverage totals (no site details).

## 1.4.1

- Points schedule CSV: plain numbers such as `-40` are no longer prefixed with an apostrophe;
  formula-like text is still neutralised.

## 1.4.0

- Live point health: the equipment list shows how many mapped points are offline
  (`unavailable`/`unknown`) or stale (analog feedback without a report for over 1 hour; setpoints
  and commands are never marked stale). Details appear as review items.
- Unit check against the live entity: flags a unit different from the template (for example °C
  instead of °F) or an analog entity that reports no unit.
- One-click review aid: "Mark N matching units as verified" sets `unit_verified` only where the
  live unit equals the template unit; the change stays in the editor until it is saved.
- Duplicate binding detection: an entity bound twice in one equipment, or to another equipment's
  point, is flagged. One outdoor-air sensor shared as OAT by several units is expected and not
  flagged.
- Revision history: the last 10 saved revisions of each equipment are kept in a separate store
  (existing records get a baseline on first start). Any earlier revision can be restored as a new
  revision, and a deleted equipment can be re-created from its history.
- Points schedule: download every active equipment point with its binding, live value, units and
  review status as CSV (spreadsheet formulas are neutralised).

## 1.3.0

- Preserve invalid inventory entries in Store v1 and list them separately, with the reason, for
  administrator review.
- Reserve quarantined IDs and report duplicate destinations explicitly.
- Add confirmed, revision-checked deletion for archived and quarantined entries. A quarantined
  entry without a usable revision reports a null revision.
- Exclude the opposite coil valve family from heating-only and cooling-only AHUs.
- Report skipped simulation blocks and identify numeric parameters that require a value.
- Reload the catalog on entry setup and version the panel asset from the manifest.
- Keep native dashboard creation and saving validated simulation sheets as BAS Wire Sheet drafts,
  both after explicit confirmation and never overwriting existing items. Each can now also be
  downloaded as JSON for offline review.
- Raise a Repairs warning while any record is quarantined; it clears when the last one is deleted.
- Record an activity trail (created, updated, archived, restored, duplicated, imported, deleted,
  with user and revision) in a separate store, shown as Recent activity in the panel and logged at
  INFO. Inventory records keep the 1.2.0 shape, so a rollback still loads them.
- Download a full inventory backup from the panel. Importing that file restores only the records
  that are missing; existing records are never overwritten.
- Add Home Assistant diagnostics with counts, quarantine reasons and recent actions only (no names,
  locations, notes, bindings or user names).
- Add CI (ruff, panel syntax, JSON, version/changelog consistency, tests) and safety regression
  tests asserting that every template's exports, native dashboards and test benches stay free of
  services, automations, actions, writes and deployment.
