"""UI de demo (Streamlit) para el agente UIS. Consume la API FastAPI, no llama
al agente directamente, para mantener una sola puerta de entrada al backend."""

from __future__ import annotations

import os

import httpx
import streamlit as st

API_URL = os.environ.get("AGENT_API_URL", "http://localhost:8000")

st.set_page_config(page_title="Agente UIS")
st.title("Agente administrativo UIS")
st.caption(
    "Responde preguntas sobre acuerdos, reglamentos, estatutos y politicas de la "
    "Universidad Industrial de Santander, citando la fuente real de cada respuesta."
)

if "historial" not in st.session_state:
    st.session_state.historial = []

for turno in st.session_state.historial:
    with st.chat_message(turno["rol"]):
        st.markdown(turno["contenido"])

pregunta = st.chat_input("Escribe tu pregunta sobre normativa UIS...")

if pregunta:
    st.session_state.historial.append({"rol": "user", "contenido": pregunta})
    with st.chat_message("user"):
        st.markdown(pregunta)

    with st.chat_message("assistant"):
        with st.spinner("Consultando documentos..."):
            try:
                resp = httpx.post(f"{API_URL}/chat", json={"pregunta": pregunta}, timeout=120)
                resp.raise_for_status()
                respuesta = resp.json()["respuesta"]
            except httpx.HTTPStatusError as exc:
                try:
                    detalle = exc.response.json().get("detail", str(exc))
                except ValueError:
                    detalle = str(exc)
                respuesta = f"No se pudo obtener respuesta ({exc.response.status_code}): {detalle}"
            except httpx.HTTPError as exc:
                respuesta = f"Error al consultar la API del agente ({API_URL}): {exc}"
        st.markdown(respuesta)

    st.session_state.historial.append({"rol": "assistant", "contenido": respuesta})
