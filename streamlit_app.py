"""Legacy fallback interface.

The supported presentation interface is now the React app in frontend/.
This fallback intentionally accepts arbitrary scenario text and contains no
preloaded textbook cases.
"""

import streamlit as st

from fyp_eta.ollama_adapter import extract_with_ollama


st.set_page_config(page_title="ETA Risk Assessment - Legacy", layout="centered")
st.title("Event Tree Risk Assessment")
st.info("Use the React frontend for the full presentation experience. This legacy page accepts only a new scenario written by you.")
scenario = st.text_area("Write a process-safety scenario", height=220, placeholder="Describe the initiating event, safeguards, probabilities, and consequences...")
if st.button("Extract engineering inputs") and scenario.strip():
    try:
        result = extract_with_ollama(scenario)
        initiating = result.get("initiating_event", {})
        st.success("Engineering inputs extracted. Review them before calculation.")
        st.write(f"Initiating event: {initiating.get('name', 'Not identified')}")
        st.write(f"Frequency: {initiating.get('frequency_per_year', 'Not provided')} occurrences/year")
        st.write("Safety functions:")
        for function in result.get("safety_functions", []):
            st.write(f"- {function.get('name', 'Unnamed')}: failure probability {function.get('failure_probability_on_demand', 'not provided')}")
        if result.get("uncertainties"):
            st.warning("Needs clarification: " + "; ".join(result["uncertainties"]))
    except RuntimeError as exc:
        st.error(str(exc))
