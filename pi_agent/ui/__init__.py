"""On-device screen: a 320x240 ST7789 panel (Waveshare Pico-LCD-2 on the bench).

screens.py draws each UI state with Pillow; st7789.py pushes frames over SPI.
Run `python -m pi_agent.ui --demo` to cycle the screens on the panel.
"""
