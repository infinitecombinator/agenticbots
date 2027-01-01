/**
 * Lets the job bots read and update this spreadsheet. See README.md for setup.
 * Runs inside your Google account; callers must send the secret token.
 */
var APPLICATIONS = 'Applications';
var CLAIMS = 'Bot Claims';  // created on first use
var ACCOUNTABILITY = 'Accountability ';  // the tab name ends with a space
var TIME_ZONE = 'America/Chicago';
var FIRST_SUNDAY = '2026-12-13';  // counted in cell B64; each later week is 4 rows down
var FIRST_ROW = 64;

/** Run once from the editor. The token appears in the execution log. */
function setup() {
  var props = PropertiesService.getScriptProperties();
  if (!props.getProperty('TOKEN')) props.setProperty('TOKEN', Utilities.getUuid() + Utilities.getUuid());
  SpreadsheetApp.getActiveSpreadsheet().getSheetByName(APPLICATIONS).getName();
  console.log('Token: ' + props.getProperty('TOKEN'));
}

function doPost(e) {
  var result;
  try {
    var body = JSON.parse(e.postData.contents);
    var token = PropertiesService.getScriptProperties().getProperty('TOKEN');
    if (!token || body.token !== token) throw new Error('wrong token');
    if (body.action === 'list') result = {rows: listRows_(), claims: listClaims_()};
    else if (body.action === 'claim') result = claim_(body.job, 'applying');
    else if (body.action === 'unsure') result = claim_(body.job, 'unsure');
    else if (body.action === 'unclaim') result = unclaim_(body.job.id);
    else if (body.action === 'add') result = addRow_(body.job);
    else throw new Error('unknown action');
    result.ok = true;
  } catch (err) {
    result = {ok: false, error: String(err.message || err)};
  }
  return ContentService.createTextOutput(JSON.stringify(result)).setMimeType(ContentService.MimeType.JSON);
}

function applications_() {
  return SpreadsheetApp.getActiveSpreadsheet().getSheetByName(APPLICATIONS);
}

function listRows_() {
  var sheet = applications_();
  if (sheet.getLastRow() < 2) return [];
  return sheet.getRange(2, 1, sheet.getLastRow() - 1, 12).getDisplayValues()
    .filter(function (r) { return r[1]; })
    .map(function (r) { return {date: r[0], company: r[1], title: r[2], notes: r[11]}; });
}

function locked_(work) {
  var lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    return work();
  } finally {
    SpreadsheetApp.flush();
    lock.releaseLock();
  }
}

function claims_() {
  var book = SpreadsheetApp.getActiveSpreadsheet();
  var sheet = book.getSheetByName(CLAIMS);
  if (!sheet) {
    sheet = book.insertSheet(CLAIMS, book.getSheets().length);
    sheet.getRange('A:G').setNumberFormat('@');  // keep times as plain text
    sheet.getRange(1, 1, 1, 7).setValues([['Claimed at (UTC)', 'Company', 'Role', 'Link', 'Bot', 'Status', 'ID']]);
  }
  return sheet;
}

/** Oldest first: when two bots claim the same job, the upper row wins. */
function listClaims_() {
  var sheet = claims_();
  if (sheet.getLastRow() < 2) return [];
  return sheet.getRange(2, 1, sheet.getLastRow() - 1, 7).getDisplayValues()
    .map(function (r, i) {
      return {row: i + 2, at: r[0], company: r[1], title: r[2], url: r[3], bot: r[4], status: r[5], id: r[6]};
    })
    .filter(function (c) { return c.company || c.url; });
}

function claim_(job, status) {
  return locked_(function () {
    var sheet = claims_();
    var mine = listClaims_().filter(function (c) { return c.id === job.id; })[0];
    sheet.getRange(mine ? mine.row : sheet.getLastRow() + 1, 1, 1, 7).setValues([[
      new Date().toISOString().slice(0, 19) + 'Z', plain_(job.company), plain_(job.title),
      plain_(job.url), plain_(job.bot), status, job.id
    ]]);
    SpreadsheetApp.flush();
    return {claims: listClaims_()};
  });
}

/** Clears cells instead of deleting rows, so row numbers never shift under another bot. */
function removeClaim_(id) {
  listClaims_().filter(function (c) { return id && c.id === id; })
    .forEach(function (c) { claims_().getRange(c.row, 1, 1, 7).clearContent(); });
}

function unclaim_(id) {
  return locked_(function () { removeClaim_(id); return {}; });
}

/** Job sites supply this text, so never let it run as a formula. */
function plain_(value) {
  var text = String(value || '').slice(0, 2000);
  return /^[=+\-@\t\r]/.test(text) ? "'" + text : text;
}

function addRow_(job) {
  return locked_(function () {
    // Sent again after a lost reply: do not add it twice
    var marker = '[' + job.id + ']';
    if (listRows_().some(function (r) { return r.notes.indexOf(marker) !== -1; })) {
      removeClaim_(job.id);
      return {added: false};
    }
    var when = new Date(job.applied_at);
    var sheet = applications_();
    sheet.insertRowBefore(2);
    sheet.getRange(2, 1, 1, 12).setValues([[
      Utilities.formatDate(when, TIME_ZONE, 'MM/dd/yyyy'), plain_(job.company), plain_(job.title),
      plain_(job.location), plain_(job.salary), '', '', '', '', 'Await application review',
      plain_(job.resume), plain_(job.notes + ' ' + marker)
    ]]);
    removeClaim_(job.id);
    return {added: true, counted: count_(when)};
  });
}

/** Add 1 to the day's cell. Returns the cell, or '' if there is no safe place for it. */
function count_(when) {
  var day = Utilities.formatDate(when, TIME_ZONE, 'yyyy-MM-dd');
  var days = Math.round((Date.parse(day) - Date.parse(FIRST_SUNDAY)) / 86400000);
  if (days < 0) return '';
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(ACCOUNTABILITY);
  var row = FIRST_ROW + 4 * Math.floor(days / 7);
  if (row > sheet.getMaxRows() || !/^Week /.test(sheet.getRange(row - 1, 1).getDisplayValue())) return '';
  var cell = sheet.getRange(row, 2 + days % 7);
  var value = cell.getValue();
  if (cell.getFormula() || (value !== '' && typeof value !== 'number')) return '';
  cell.setValue((value || 0) + 1);
  return cell.getA1Notation();
}
