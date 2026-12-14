/**
 * Time in the home's time zone: offsets, clock changes, the bounds of a day, and the calendar of
 * the home (its zone and today's and tomorrow's dates).
 */

import { HOUR_MS, homeTimeZone } from "./util.js";

// How far a time zone is ahead of UTC at a moment (ms); undefined: the browser's
// Kept per zone: building an Intl format is the costly part
const ZONE_FORMATS = new Map();
export function zoneOffset(time, zone) {
  const key = zone || "";
  if (!ZONE_FORMATS.has(key)) {
    ZONE_FORMATS.set(
      key,
      new Intl.DateTimeFormat("en-US", {
        timeZone: zone,
        hourCycle: "h23",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      })
    );
  }
  const parts = ZONE_FORMATS.get(key).formatToParts(new Date(time));
  const v = Object.fromEntries(parts.map((part) => [part.type, Number(part.value)]));
  return Date.UTC(v.year, v.month - 1, v.day, v.hour, v.minute, v.second) - (time - (time % 1000));
}

// The mark of a wall-clock hour that occurs twice (the clocks go back): "ᴬ" the first time, "ᴮ"
// the second; "" at any other moment. The end of the first pass (the same moment as the start of
// the second) is "ᴮ" too, so a range reads "02:00ᴬ–02:00ᴮ" rather than "02:00–02:00"
export const REPEAT_MARKS = { first: "\u1D2C", second: "\u1D2E" };
export function repeatMark(time, zone) {
  const offset = zoneOffset(time, zone);
  if (zoneOffset(time + HOUR_MS, zone) < offset) return REPEAT_MARKS.first;
  if (zoneOffset(time - HOUR_MS, zone) > offset) return REPEAT_MARKS.second;
  return "";
}

// The zone's abbreviation at a moment ("CEST", "CET"), as the language writes it. Some languages
// (English) only know an offset ("GMT+2") for zones outside their region: then British English is
// tried, and failing that the offset stays
function zoneAbbreviation(date, language, zone) {
  let name = "";
  for (const locale of [language, "en-GB"]) {
    const part = new Intl.DateTimeFormat(locale, { timeZone: zone, timeZoneName: "short" })
      .formatToParts(date)
      .find((p) => p.type === "timeZoneName");
    name = part ? part.value : "";
    if (name && !/^(GMT|UTC)[+\u2212-]/.test(name)) break;
  }
  return name.replace(/^GMT/, "UTC");
}

// Whether the clocks change within a block of hours: "back" (one of its hours occurs twice),
// "forward" (an hour is skipped) or "". An hour that starts a repeated one is "back" itself, the
// hour before a skipped one "forward" (it ends at the change)
export function clockChange(start, end, zone, isHour) {
  if (isHour) {
    if (repeatMark(start, zone)) return "back";
    return zoneOffset(end, zone) > zoneOffset(start, zone) ? "forward" : "";
  }
  const delta = zoneOffset(end - 1, zone) - zoneOffset(start, zone);
  return delta < 0 ? "back" : delta > 0 ? "forward" : "";
}

// The same clock time a day earlier (the clocks may have changed in between)
export function sameClockDayBefore(time, zone) {
  const earlier = time - 24 * HOUR_MS;
  return earlier + zoneOffset(time, zone) - zoneOffset(earlier, zone);
}

// Midnight starting a calendar date (YYYY-MM-DD) in the home's time zone, and the next one
export function dayBounds(date, zone) {
  const [year, month, day] = date.split("-").map(Number);
  const midnight = (d) => {
    const utc = Date.UTC(year, month - 1, d);
    return utc - zoneOffset(utc - zoneOffset(utc, zone), zone);
  };
  return [midnight(day), midnight(day + 1)];
}

// The start of the hour (or quarter hour) a moment falls in, on a zone's clock
export function localFloor(time, size, zone) {
  const local = time + zoneOffset(time, zone);
  return time - (((local % size) + size) % size);
}

// The hour (0–23) a moment falls in, on a zone's clock
export function hourOf(time, zone) {
  return Math.floor((time - localFloor(time, 24 * HOUR_MS, zone)) / HOUR_MS);
}

// The clocks a card can show its times on: the home's (default), Home Assistant's or the
// browser's. The days stay the home's whichever it is: Tibber's days, as the sensors cut them
export const CLOCK_ZONES = ["home", "server", "browser"];

// A home's calendar from the price sensor `stateObj` (see homeTimeZone), its times on the clock
// `shown` (see CLOCK_ZONES): `zone` cuts the days and names them, the clock zone (undefined: the
// browser's) shows the times; the cards ask it rather than pick a zone. Kept per language and
// zones: building an Intl format is the costly part
const CALENDARS = new Map();
export function homeCalendar(hass, stateObj, shown) {
  const { language } = hass;
  const zone = homeTimeZone(hass, stateObj);
  const clockZone = shown === "browser" ? undefined : shown === "server" ? hass.config.time_zone : zone;
  const key = `${language}|${zone}|${clockZone}`;
  if (!CALENDARS.has(key)) {
    const day = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: zone });
    const clockFormat = new Intl.DateTimeFormat(language, {
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
      timeZone: clockZone,
    });
    const hourFormat = new Intl.DateTimeFormat(language, { hour: "2-digit", hourCycle: "h23", timeZone: clockZone });
    // A home hour that doesn't start on the hour of the clock shown (a half-hour offset) keeps its
    // minutes: "05:30", not "05"
    const hourName = (time) =>
      localFloor(time, HOUR_MS, clockZone) === time
        ? hourFormat.format(new Date(time)).replace(/\D+$/, "")
        : clockFormat.format(new Date(time));
    const mark = (time) => repeatMark(time, clockZone);
    CALENDARS.set(key, {
      zone,
      // Calendar date (YYYY-MM-DD) of a moment, in the home's time zone
      dateOf: (time) => day.format(new Date(time)),
      // The hour of the home's day a moment falls in (0–23), for its parts of the day
      homeHour: (time) => hourOf(time, zone),
      weekday: new Intl.DateTimeFormat(language, { weekday: "long", timeZone: zone }),
      dayMonth: new Intl.DateTimeFormat(language, { day: "numeric", month: "long", timeZone: zone }),
      weekdayShort: new Intl.DateTimeFormat(language, { weekday: "short", timeZone: zone }),
      // On the clock shown: the hour of a moment (0–23), the start of its hour or quarter hour,
      // whether the clocks change in a block and the mark of a repeated hour
      clockHour: (time) => hourOf(time, clockZone),
      clockFloor: (time, size) => localFloor(time, size, clockZone),
      clockOffset: (time) => zoneOffset(time, clockZone),
      clockChange: (start, end, isHour) => clockChange(start, end, clockZone, isHour),
      repeatMark: mark,
      // A time of day, marked where the clocks go back and it occurs twice (see repeatMark)
      clock: {
        format: (date) => clockFormat.format(date) + mark(date.getTime()),
      },
      // The same with the zone's own abbreviation, for tooltips, the chart's cursor tag and dialogs:
      // "02:15 (CEST)", "02:15 (CET)"
      clockLong: {
        format: (date) =>
          clockFormat.format(date) + (mark(date.getTime()) ? ` (${zoneAbbreviation(date, language, clockZone)})` : ""),
      },
      // The number of an hour on the clock shown ("02"), and its label, marked like the clock
      zoneName: (time) => zoneAbbreviation(new Date(time), language, clockZone),
      hourName,
      hourTag: (time) => hourName(time) + mark(time),
      // An hour of the home's day (a part of the day's bound, 0–24) as the clock shown reads it today
      homeHourName: (hour) => hourName(dayBounds(day.format(new Date()), zone)[0] + hour * HOUR_MS),
    });
  }
  return CALENDARS.get(key);
}
