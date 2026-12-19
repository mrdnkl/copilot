#!/usr/bin/env python3
"""
Script de descarga y actualización de canales PPV.st (HLS / M3U)
Consulta la API de PPV (api.ppv.st / api.ppv.cx) para obtener canales 24/7 y eventos en directo,
resuelve las URLs .m3u8 reales desde sus embeds con Playwright y genera: lista_ppv.m3u
"""

import os
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import urlparse

import requests
from playwright.sync_api import sync_playwright

API_ENDPOINTS = [
    "https://api.wdtv.app/api/free/events",
]

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

API_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://wdtv.app",
    "Referer": "https://wdtv.app/",
}


def obtener_eventos():
    """Fetch event records from the API's top-level `events` array."""
    for url in API_ENDPOINTS:
        try:
            print(f"Consultando API WDTV: {url} ...")
            response = requests.get(url, headers=API_HEADERS, timeout=12)
            response.raise_for_status()
            data = response.json()

            if not isinstance(data, dict) or data.get("ok") is False:
                print(f"  ✗ Respuesta no válida desde {url}")
                continue

            events = data.get("events")
            if not isinstance(events, list):
                print(f"  ✗ La respuesta de {url} no contiene una lista 'events'")
                continue

            print(f"  ✓ Respuesta válida desde {url}")
            return [event for event in events if isinstance(event, dict)]
        except (requests.RequestException, ValueError) as error:
            print(f"  ✗ Error en {url}: {error}")

    return None


def mostrar_eventos(eventos):
    """Print event metadata without opening embeds or resolving media URLs."""
    print(f"\nEventos encontrados: {len(eventos)}")
    for index, event in enumerate(eventos, 1):
        print(f"\n{index}. {event.get('title') or '(Sin título)'}")
        print(f"   ID: {event.get('id') or '-'}")
        print(f"   Categoría: {event.get('category') or '-'}")
        print(f"   Inicio: {event.get('starts_at') or '-'}")
        print(f"   Fin: {event.get('ends_at') or '-'}")
        if event.get("poster"):
            print(f"   Poster: {event['poster']}")


def main():
    eventos = obtener_eventos()
    if eventos is None:
        print("✗ No se pudieron obtener los eventos de WDTV.")
        return False

    mostrar_eventos(eventos)
    return True


if __name__ == "__main__":
    sys.exit(0 if main() else 1)

