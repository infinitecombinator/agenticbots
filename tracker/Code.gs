/**
 * Lets the job bots read and update this spreadsheet. See README.md for setup.
 * Runs inside your Google account; callers must send the secret token.
 */
var APPLICATIONS = 'Applications';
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
    if (body.action === 'list') result = {rows: listRows_()};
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

/** Job sites supply this text, so never let it run as a formula. */
function plain_(value) {
  var text = String(value || '').slice(0, 2000);
  return /^[=+\-@\t\r]/.test(text) ? "'" + text : text;
}

function addRow_(job) {
  var lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    // Sent again after a lost reply: do not add it twice
    var marker = '[' + job.id + ']';
    if (listRows_().some(function (r) { return r.notes.indexOf(marker) !== -1; })) return {added: false};
    var when = new Date(job.applied_at);
    var sheet = applications_();
    sheet.insertRowBefore(2);
    sheet.getRange(2, 1, 1, 12).setValues([[
      Utilities.formatDate(when, TIME_ZONE, 'MM/dd/yyyy'), plain_(job.company), plain_(job.title),
      plain_(job.location), plain_(job.salary), '', '', '', '', 'Await application review',
      plain_(job.resume), plain_(job.notes + ' ' + marker)
    ]]);
    SpreadsheetApp.flush();
    return {added: true, counted: count_(when)};
  } finally {
    lock.releaseLock();
  }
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
