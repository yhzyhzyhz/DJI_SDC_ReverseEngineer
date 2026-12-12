# DJI_SDC_ReverseEngineer
Reverse engineer on DJI SDC ports.

## SDC port
The SDC port is very similar to the Amess XT120 connector with minor difference on plastics. 
With 2 main connector for high power path and 4 signal pins.
The two power pins are 5.5mm barrel connector and 4 signal pins are 2mm.

We use the same way Amess used to number the signal pins:

![alt text](Pictures/image.png)

There are no GND on signal pins, all voltage reference to the main Negative pin.

Pin functions as bellow:

1. +5V VCC: Provide power to peripheral device. Provide external 5V will wake up the DJI Power (MPPT charging module will do this.)
2. ID: Analog input with internal 10KΩ pull up to 3.3V
3. SCL or TxD: For charging drone battery using SMBUS it's SCL; For other devices it's serial TxD
(Tx from Power unit, Rx of peripheral device)
4. SDA or RxD

Both pin 3 and 4 are 3.3V Logic.

## ID pin

Power unit have internal pull up resistor. The device connected should have a pull down resistor to GND. 
This can be tested easily using a multi-meter.

So far the known resistors are:

* 1K Charger, MPPT and car charger seem both using 1K. pin 3 and 4 will be in serial port communicating with the charger. 

* 2.2K This is used for SMBUS drone battery charging. On the drone battery side the pull down resistor will be connected to GND. Thus when the cable is only attached to power unit without the drone battery the screen will not show anything, because the pull down resistor is floating on the other side.
When battery is connected, the 2.2K pull down is complete. The pin 3 and 4 will be in SMBUS mode. reading the battery info and start charge the drone battery.

    Note. Not all drone battery use SMBUS to communicate. Some drone battery using serial port.Those battery charging cable may use a different ID resistor. If you have such cable, welcome to share the value you measured.

* 12K This resistor will directly put the SDC in 12V output. The SDC to XT60 or car power is using this. No digital communication needed.

* 18K Similar to 12V, instead the output voltage is 24V

* 45K Extension battery pack. Also serial port.

## Serial Port Protocol

When pin 3 and 4 are in serial port mode. the parameter is: 115200 8N1

The frames are DJI's standard **DUML v1** frames, the same format DJI uses between
drones, remotes, batteries and the PC (see
[dji-firmware-tools](https://github.com/o-gs/dji-firmware-tools), `comm_dat2pcap.py`).
`duml.py` in this repo encodes, decodes and validates them; run `python3 duml.py`
for a self-test. Byte index starts from 0.

| Byte | Field | Notes |
|---|---|---|
| 0 | `0x55` | Start of frame |
| 1-2 | Length + version | uint16 LE. Bits 0-9 are the whole frame length (start byte and CRC included), bits 10-15 the version, always 1. That is why byte 2 is `0x04` for every frame under 256 bytes. |
| 3 | Header CRC8 | CRC8 over bytes 0-2 (poly 0x31 reflected, init 0x77). It depends only on the length. |
| 4 | Sender | Bits 0-4 device type, bits 5-7 device index. `0xAB` = battery (type 11) index 5, the power unit. `0xEB` = battery index 7. |
| 5 | Receiver | Same layout. `0x00` = any device, used before the peer's address is known. |
| 6-7 | Sequence number | uint16 LE. A reply reuses the request's number. |
| 8 | Command type | Bit 7 set = this frame is a reply. Bits 5-6 = acknowledgement wanted (0 none, 1 before execution, 2 after execution). So `0x40` is a request wanting a reply, `0x80` is a reply, `0x00` is a request that wants no reply. |
| 9 | Command set | `0x00` = general (`0x00/0x01` is the standard version query). `0x5A` is used for the power/charger commands. |
| 10 | Command id | Together with the command set, this is the real frame type. |
| 11.. | Payload | Variable length. |
| last 2 | CRC16 | uint16 LE over everything before it (poly 0x1021 reflected, init 0x3692). This is the same CRC as the "init 0x496C, RefIn/RefOut" settings in `host_mppt.py`: 0x496C bit-reversed is 0x3692. |

### Byte 3 and the frame names below

The frame names used below (`0x38`, `0x9C`, ...) are byte 3, the header CRC8.
Because it depends only on the frame length, each name really means "a frame
of this length":

| Name (byte 3) | Frame length | Known command |
|---|---|---|
| `0x66` | 14 | `00/01` version query, `5A/01` handshake, `5A/02` MPPT status request |
| `0x38` | 23 | `5A/03` set output voltage/current |
| `0xFC` | 22 (or 271; no capture to confirm) | sent to the expansion battery |
| `0x20` | 24 | MPPT reply to `0x38` |
| `0x9C` | 42 | MPPT reply to the status request |
| `0x2D` | 203 | expansion battery status |

Two different commands with the same length get the same byte 3 (all three
14-byte requests are `0x66`), so the command set and id in bytes 9-10 are the
reliable way to tell frames apart. In the sections below the byte offsets
count from the start of the frame; the payload starts at byte 11.

The handshake in `host_mppt.py` is: power unit sends the version query `00/01`
to any device; the MPPT replies and its sender byte gives its address; the
power unit then sends `5A/01` to that address, and polls with `5A/02` and `5A/03`.

## Some decoded frames

### Class_B == 0x20:

This frame observed when 3 port MPPT is connected and sent to power unit as reply of 0x38 frame. 

Byte 12 13 are voltage. Unit is x0.01V

Byte 14 15 are current. unit is x0.01A

### Class_B == 0x2D:

Frame from expansion battery to power unit. 

Byte 77 78 are pack voltage in mV. 

Byte 85 86 are int16 pack current in mA. Positive is charging the battery pack. 

Byte 97 to 128 are 16 uint16 of single cell voltage. x0.01V


### Class_B == 0x38:

Similar to above 0x20 frame, but is sent from power unit.

Power unit will send this frame first and MPPT will reply with the same sequence number and same voltage current. 

Guessing this is the power unit update the max allowed voltage and current the charger can output. And above 0x20 is reply from charger the numbers are set. 

### Class_B == 0x66:

Power unit request information from MPPT module. 

### Class_B == 0x9C:

MPPT reply to power unit 0x66 request. 

Byte 16 17 are output voltage. For 3 port MPPT This is the SDC port voltage shown on LCD. For single port MPPT, this value is always 0. 

Byte 18 19 are current. For single port MPPT, this value is always 0. 

Byte 20 21 are input voltage in x0.01V. For single port MPPT this is input voltage and the SDC port voltage shown on LCD; For 3 port MPPT this might be the DC/DC input voltage. 

Byte 22 23 are input current in x0.01A

Byte 24 is how many inputs available (0, 1, 2, 3 on 3 port MPPT module. For single port MPPT, this value is always 0). 

Byte 25 indicate charging or not (0x00 when current is 0; 0x01 when charging). 

Byte 26 27 are input power x1W. This is the number shown on LCD. 

Byte 28 29 are temperature x0.1. 

Byte 30 31 are MPPT first input port voltage. 

Byte 32 33 are second port voltage. 

Byte 34 35 are third port voltage. 

### Class_B == 0xFC:

Frame sent to expansion battery. 

Byte 17 bit 0 seems indicate the LCD screen on/off. 
