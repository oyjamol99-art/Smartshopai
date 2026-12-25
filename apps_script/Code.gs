/**
 * SmartShop AI — Google Sheets Web App Bridge (Google Apps Script)
 *
 * Qo'llab-quvvatlanadigan amallar:
 * - GET:  health, list
 * - POST: append, append_rows, upsert_user, decrement_stock,
 *         update_order_status, update_payment_status, update_product_image
 *
 * Yangilash:
 * 1. Apps Script (Код.gs) da eski kodni o'chirib, ushbu kodni joylashtiring va Saqlang (Ctrl+S).
 * 2. Deploy -> Manage deployments -> Edit (qalamcha) ->
 *    Version: "New version" -> Deploy.
 */

const SPREADSHEET_ID = "1HOcyrTOScpWMHk-by-2PhORcUS5eqexc0k_Rm6KcKt4";
const SECRET_TOKEN = "";

function _getSpreadsheet() {
  if (SPREADSHEET_ID) {
    return SpreadsheetApp.openById(SPREADSHEET_ID);
  }
  return SpreadsheetApp.getActiveSpreadsheet();
}

function _jsonResponse(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function _isAuthorized(token) {
  if (!SECRET_TOKEN) return true;
  return token === SECRET_TOKEN;
}

function _getSheetRecords(sheetName) {
  const ss = _getSpreadsheet();
  const sheet = ss.getSheetByName(sheetName);
  if (!sheet) return [];
  const values = sheet.getDataRange().getValues();
  if (values.length < 2) return [];
  const headers = values[0].map(String);
  const rows = [];
  for (let i = 1; i < values.length; i++) {
    const record = {};
    for (let j = 0; j < headers.length; j++) {
      record[headers[j]] = values[i][j];
    }
    rows.push(record);
  }
  return rows;
}

function doGet(e) {
  const params = (e && e.parameter) || {};
  if (!_isAuthorized(params.secret || "")) {
    return _jsonResponse({ ok: false, error: "Unauthorized" });
  }
  const action = params.action || "health";
  const ss = _getSpreadsheet();

  if (action === "health") {
    return _jsonResponse({ ok: true, title: ss.getName() });
  }
  if (action === "list") {
    const sheetName = params.sheet || "Products";
    return _jsonResponse({ ok: true, rows: _getSheetRecords(sheetName) });
  }
  return _jsonResponse({ ok: false, error: "Unknown action" });
}

function doPost(e) {
  let payload = {};
  try {
    payload = JSON.parse((e && e.postData && e.postData.contents) || "{}");
  } catch (err) {
    return _jsonResponse({ ok: false, error: "Invalid JSON" });
  }

  if (!_isAuthorized(payload.secret || "")) {
    return _jsonResponse({ ok: false, error: "Unauthorized" });
  }

  const ss = _getSpreadsheet();
  const action = payload.action || "";
  const sheetName = payload.sheet || "";
  const sheet = ss.getSheetByName(sheetName);
  if (!sheet) {
    return _jsonResponse({ ok: false, error: "Sheet not found: " + sheetName });
  }

  if (action === "append") {
    const row = payload.row || [];
    sheet.appendRow(row);
    return _jsonResponse({ ok: true });
  }

  if (action === "append_rows") {
    const rows = payload.rows || [];
    for (let i = 0; i < rows.length; i++) {
      sheet.appendRow(rows[i]);
    }
    return _jsonResponse({ ok: true, appended: rows.length });
  }

  if (action === "upsert_user") {
    const userId = String(payload.user_id || "");
    const row = payload.row || [];
    const values = sheet.getDataRange().getValues();
    for (let i = 1; i < values.length; i++) {
      if (String(values[i][0]) === userId) {
        if (row[3] && !String(values[i][3] || "").trim()) {
          sheet.getRange(i + 1, 4).setValue(row[3]);
        }
        return _jsonResponse({ ok: true, existed: true });
      }
    }
    sheet.appendRow(row);
    return _jsonResponse({ ok: true, existed: false });
  }

  if (action === "decrement_stock") {
    const items = payload.items || [];
    const values = sheet.getDataRange().getValues();
    if (values.length < 2) {
      return _jsonResponse({ ok: true, updated: 0 });
    }
    const headers = values[0].map(function (h) { return String(h).trim().toLowerCase(); });
    const idCol = headers.indexOf("id");
    const stockCol = headers.indexOf("stock");
    if (idCol === -1 || stockCol === -1) {
      return _jsonResponse({ ok: false, error: "id or stock column missing" });
    }

    const deductMap = {};
    for (let k = 0; k < items.length; k++) {
      const pid = String(items[k].product_id || "").trim();
      const qty = Number(items[k].quantity || 0);
      if (pid && qty > 0) {
        deductMap[pid] = (deductMap[pid] || 0) + qty;
      }
    }

    let updated = 0;
    for (let i = 1; i < values.length; i++) {
      const rowId = String(values[i][idCol] || "").trim();
      if (deductMap[rowId]) {
        const currentStock = Number(values[i][stockCol] || 0);
        const nextStock = Math.max(0, currentStock - deductMap[rowId]);
        sheet.getRange(i + 1, stockCol + 1).setValue(nextStock);
        updated++;
      }
    }
    return _jsonResponse({ ok: true, updated: updated });
  }

  if (action === "update_order_status") {
    const orderId = String(payload.order_id || "").trim();
    const newStatus = String(payload.status || "").trim();
    if (!orderId || !newStatus) {
      return _jsonResponse({ ok: false, error: "order_id and status are required" });
    }
    const values = sheet.getDataRange().getValues();
    if (values.length < 2) {
      return _jsonResponse({ ok: false, error: "Orders sheet is empty" });
    }
    const headers = values[0].map(function (h) { return String(h).trim().toLowerCase(); });
    const oidCol = headers.indexOf("order_id");
    const statusCol = headers.indexOf("status");
    if (oidCol === -1 || statusCol === -1) {
      return _jsonResponse({ ok: false, error: "order_id or status column missing" });
    }

    for (let i = 1; i < values.length; i++) {
      if (String(values[i][oidCol] || "").trim() === orderId) {
        sheet.getRange(i + 1, statusCol + 1).setValue(newStatus);
        return _jsonResponse({ ok: true, order_id: orderId, status: newStatus });
      }
    }
    return _jsonResponse({ ok: false, error: "Order not found: " + orderId });
  }

  if (action === "update_payment_status") {
    const orderId = String(payload.order_id || "").trim();
    const paymentStatus = String(payload.payment_status || "").trim();
    if (!orderId || !paymentStatus) {
      return _jsonResponse({ ok: false, error: "order_id and payment_status are required" });
    }
    const values = sheet.getDataRange().getValues();
    if (values.length < 2) {
      return _jsonResponse({ ok: false, error: "Orders sheet is empty" });
    }
    const headers = values[0].map(function (h) { return String(h).trim().toLowerCase(); });
    const oidCol = headers.indexOf("order_id");
    if (oidCol === -1) {
      return _jsonResponse({ ok: false, error: "order_id column missing" });
    }
    let payCol = headers.indexOf("payment_status");
    if (payCol === -1) {
      payCol = headers.length;
      sheet.getRange(1, payCol + 1).setValue("payment_status");
    }

    for (let i = 1; i < values.length; i++) {
      if (String(values[i][oidCol] || "").trim() === orderId) {
        sheet.getRange(i + 1, payCol + 1).setValue(paymentStatus);
        return _jsonResponse({ ok: true, order_id: orderId, payment_status: paymentStatus });
      }
    }
    return _jsonResponse({ ok: false, error: "Order not found: " + orderId });
  }

  if (action === "update_product_image") {
    const productId = String(payload.product_id || "").trim();
    const imageFileId = String(payload.image_file_id || "").trim();
    if (!productId || !imageFileId) {
      return _jsonResponse({ ok: false, error: "product_id and image_file_id are required" });
    }
    const values = sheet.getDataRange().getValues();
    if (values.length < 2) {
      return _jsonResponse({ ok: false, error: "Products sheet is empty" });
    }
    const headers = values[0].map(function (h) { return String(h).trim().toLowerCase(); });
    const idCol = headers.indexOf("id");
    if (idCol === -1) {
      return _jsonResponse({ ok: false, error: "id column missing" });
    }
    let imgCol = headers.indexOf("image_file_id");
    if (imgCol === -1) {
      imgCol = headers.length;
      sheet.getRange(1, imgCol + 1).setValue("image_file_id");
    }

    for (let i = 1; i < values.length; i++) {
      if (String(values[i][idCol] || "").trim() === productId) {
        sheet.getRange(i + 1, imgCol + 1).setValue(imageFileId);
        return _jsonResponse({ ok: true, product_id: productId });
      }
    }
    return _jsonResponse({ ok: false, error: "Product not found: " + productId });
  }

  return _jsonResponse({ ok: false, error: "Unknown action" });
}
