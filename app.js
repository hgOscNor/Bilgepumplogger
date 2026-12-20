"use strict";

async function requestJson(path) {
    const response = await fetch(path);
    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || "Request failed");
    }
    return data;
}

function showMessage(message) {
    document.getElementById("message").textContent = message;
}

async function refreshStatus() {
    const status = await requestJson("/api/status");
    document.getElementById("led-state").textContent = status.led.toUpperCase();
    document.getElementById("date").value = status.date;
}

function renderLogs(data) {
    const body = document.getElementById("logs");
    body.replaceChildren();
    if (!data.logs.length) {
        showMessage("No records found for this time range.");
        return;
    }
    showMessage("");
    data.logs.forEach((entry) => {
        const row = document.createElement("tr");
        const time = document.createElement("td");
        const temperature = document.createElement("td");
        const values = entry.values || [];
        time.textContent = entry.timestamp.split("T")[1].slice(0, 8);
        temperature.textContent = values.length ? `${values[0]} °C` : "";
        row.append(time, temperature);
        body.append(row);
    });
}

async function searchLogs(event) {
    if (event) {
        event.preventDefault();
    }
    const query = new URLSearchParams({
        date: document.getElementById("date").value,
        start: document.getElementById("start").value,
        end: document.getElementById("end").value
    });
    try {
        const data = await requestJson(`/api/logs?${query.toString()}`);
        renderLogs(data);
    } catch (error) {
        document.getElementById("logs").replaceChildren();
        showMessage(error.message);
    }
}

async function setLed(state) {
    try {
        await requestJson(`/api/led?state=${state}`);
        await refreshStatus();
    } catch (error) {
        showMessage(error.message);
    }
}

async function syncClock() {
    const now = new Date();
    const timestamp = [
        now.getFullYear(), now.getMonth() + 1, now.getDate(), now.getDay(),
        now.getHours(), now.getMinutes(), now.getSeconds()
    ].join(",");
    try {
        const response = await fetch(`/api/sync?ts=${timestamp}`);
        if (!response.ok) {
            throw new Error("Clock synchronization was rejected");
        }
    } catch (error) {
        console.warn("Clock synchronization failed:", error);
    }
}

document.addEventListener("DOMContentLoaded", async () => {
    document.getElementById("lookup-form").addEventListener("submit", searchLogs);
    document.querySelectorAll("[data-led]").forEach((button) => {
        button.addEventListener("click", () => setLed(button.dataset.led));
    });
    await syncClock();
    try {
        await refreshStatus();
    } catch (error) {
        showMessage(error.message);
    }
});
