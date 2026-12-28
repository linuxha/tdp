# Functional Specification Document (FSD)

This is a python program that takes a JSONL file, parses it into JSON for only one "Radio Name" and then send the reformatted data to both Google drive as the <Radio Name>.json and to a Google Spreadsheet tab called: Waverider. Any messages not matching <Radio Name> will be logged using the logging library.

Configurable parameters will be kept in the config.ini using the configparser library. Google credentials will be in JSON format in credentials.json.

Example input line from the jsonl file:

{"Radio Name": "Meshtastic 202e", "Date/Time": "2026-11-20 14:23:58", "Message": "Shark River Sensor 2\r\nT: 30.5 °C\r\nPress.: 1025 hPa\r\nHum.: 30 %\r\nAverage Distance: 175 cm, SD: 0 cm; \r\n0 175, 1 175, 2 175, 3 175, 4 175, 5 175, 6 175, 7 175, 8 175, 9 175 \r\n"}

Reformatted to:

{
  "data": [
    {
      "Radio Name": "Meshtastic 202e",
      "Date/Time": "2026-11-20 14:23:58",
      "Message": "Shark River Sensor 2\r\nT: 30.5 °C\r\nPress.: 1025 hPa\r\nHum.: 30 %\r\nAverage Distance: 175 cm, SD: 0 cm; \r\n
0 175, 1 175, 2 175, 3 175, 4 175, 5 175, 6 175, 7 175, 8 175, 9 175 \r\n",
      "Source": "Shark River Sensor 2",
      "T °C": 30.5,
      "P hPa": 1025,
      "Hum": 30,
      "Average Distance": 175,
      "SD": 0,
      "data": [
        175,
        175,
        175,
        175,
        175,
        175,
        175,
        175,
        175,
        175
      ]
    }
  ]
}

The new json data array will contain the current reformatted jsonl lines that match.
