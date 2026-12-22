import streamlit as st
import pandas as pd
import plotly.express as px

st.title("Test App")
df = pd.DataFrame({"x": [1,2,3], "y": [4,5,6]})
st.dataframe(df)
fig = px.bar(df, x="x", y="y")
st.plotly_chart(fig)
st.write("Working!")
