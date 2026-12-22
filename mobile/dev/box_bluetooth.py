"""BlueZ keyboard/mouse operations for the local, authenticated mobile gateway."""
import json
import re
import secrets
import select
import sys
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

BLUEZ = 'org.bluez'
DEVICE = BLUEZ + '.Device1'
ADAPTER = BLUEZ + '.Adapter1'
AGENT = BLUEZ + '.Agent1'


def kind(props):
    icon = str(props.get('Icon', ''))
    appearance = int(props.get('Appearance', 0))
    cod = int(props.get('Class', 0))
    peripheral = (cod & 0x1f00) == 0x500
    if icon == 'input-keyboard' or appearance == 0x3c1 or (peripheral and cod & 64):
        return 'keyboard'
    if icon == 'input-mouse' or appearance == 0x3c2 or (peripheral and cod & 128 and (cod & 60) == 0):
        return 'mouse'
    # Some LE peripherals advertise HID and a name but no Appearance or Class.
    hid = any(str(u).lower() in ('00001812-0000-1000-8000-00805f9b34fb',
                                '00001124-0000-1000-8000-00805f9b34fb') for u in props.get('UUIDs', []))
    if hid and not (appearance or peripheral or icon.startswith('input-')):
        name = str(props.get('Name', '')).casefold()
        if re.search(r'keyboard|键盘|\bmx keys\b|\blogi(?:tech)? k\d{3}\b', name):
            return 'keyboard'
        if re.search(r'mouse|鼠标|trackball|\bmx (master|anywhere)\b|\blogi(?:tech)? m\d{3}\b', name):
            return 'mouse'
    return None


def emit(**fields):
    print(json.dumps(fields), flush=True)


class Rejected(dbus.DBusException):
    _dbus_error_name = 'org.bluez.Error.Rejected'


class PairAgent(dbus.service.Object):
    """Only handle the selected Device1.Pair call. Never request default agent."""
    def __init__(self, bus, target):
        super().__init__(bus, '/raytone/mobile/agent')
        self.target = target
        self.owner = bus.get_name_owner(BLUEZ)

    def check(self, device, sender):
        if sender != self.owner or device != self.target:
            raise Rejected('Unexpected pairing request')

    @dbus.service.method(AGENT, in_signature='ouq', out_signature='', sender_keyword='sender')
    def DisplayPasskey(self, device, passkey, entered, sender=None):
        self.check(device, sender)
        emit(code=f'{int(passkey):06d}', entered=int(entered))

    @dbus.service.method(AGENT, in_signature='os', out_signature='', sender_keyword='sender')
    def DisplayPinCode(self, device, pin, sender=None):
        self.check(device, sender)
        emit(code=str(pin))

    @dbus.service.method(AGENT, in_signature='o', out_signature='s', sender_keyword='sender')
    def RequestPinCode(self, device, sender=None):
        self.check(device, sender)
        pin = f'{secrets.randbelow(1000000):06d}'
        emit(code=pin)
        return pin

    @dbus.service.method(AGENT, in_signature='o', out_signature='', sender_keyword='sender')
    def RequestAuthorization(self, device, sender=None):
        self.check(device, sender)

    @dbus.service.method(AGENT, in_signature='os', out_signature='', sender_keyword='sender')
    def AuthorizeService(self, device, uuid, sender=None):
        self.check(device, sender)
        if str(uuid).lower() not in ('00001124-0000-1000-8000-00805f9b34fb', '00001812-0000-1000-8000-00805f9b34fb'):
            raise Rejected('Only HID')

    @dbus.service.method(AGENT, in_signature='', out_signature='')
    def Cancel(self):
        emit(code='')

    @dbus.service.method(AGENT, in_signature='', out_signature='')
    def Release(self):
        pass


def run(op, target):
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    def interface(path, name):
        return dbus.Interface(bus.get_object(BLUEZ, path), name)
    objects = interface('/', 'org.freedesktop.DBus.ObjectManager').GetManagedObjects
    all_objects = objects()
    adapter = next((p for p, i in all_objects.items() if ADAPTER in i), None)
    if not adapter:
        return emit(error='盒子没有可用的蓝牙适配器')
    def devices(snapshot):
        return {str(p):i[DEVICE] for p,i in snapshot.items() if DEVICE in i and i[DEVICE].get('Adapter') == adapter and kind(i[DEVICE])}
    def report():
        snapshot = objects()
        rows = [dict(id=p, name=str(d.get('Alias') or d.get('Name') or '蓝牙外设')[:64],
                     type=kind(d), paired=bool(d.get('Paired')), connected=bool(d.get('Connected')))
                for p,d in devices(snapshot).items() if not d.get('Blocked')]
        emit(powered=bool(snapshot[adapter][ADAPTER]['Powered']), devices=rows)
    if op == 'status':
        return report()
    if op == 'power':
        interface(adapter, dbus.PROPERTIES_IFACE).Set(ADAPTER, 'Powered', dbus.Boolean(True))
        return report()
    if not all_objects[adapter][ADAPTER]['Powered']:
        return emit(error='请先开启盒子蓝牙')
    if op == 'scan':
        ad = interface(adapter, ADAPTER)
        ad.StartDiscovery()
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                report()
                if select.select([sys.stdin], [], [], 1)[0]:
                    break  # Gateway closed the pipe to pair a device immediately.
            report()
        finally:
            ad.StopDiscovery()
        return
    row = devices(all_objects).get(target)
    if not row or row.get('Blocked'):
        return emit(error='设备已离开，请重新搜索')
    dev = interface(target, DEVICE)
    if op == 'disconnect':
        dev.Disconnect(timeout=12)
        return report()
    if op != 'connect':
        return emit(error='无效操作')
    if not row.get('Paired'):
        agent = PairAgent(bus, target)
        manager = interface('/org/bluez', BLUEZ + '.AgentManager1')
        manager.RegisterAgent(agent, 'DisplayOnly')
        loop = GLib.MainLoop()
        errors = []
        def failed(error):
            errors.append(error)
            loop.quit()
        try:
            dev.Pair(reply_handler=loop.quit, error_handler=failed, timeout=65)
            loop.run()
            if errors:
                try:
                    dev.CancelPairing(timeout=3)
                except dbus.DBusException:
                    pass
                raise errors[0]
            emit(code='')
        finally:
            manager.UnregisterAgent(agent)
    current = objects().get(target, {}).get(DEVICE, {})
    if not current.get('Paired'):
        return emit(error='配对未完成，请重新进入配对模式')
    if not current.get('Connected'):
        dev.Connect(timeout=20)
    report()


if __name__ == '__main__':
    try:
        run(*sys.argv[1:])
    except dbus.DBusException as exc:
        name = exc.get_dbus_name().split('.')[-1]
        emit(error={'NotReady':'蓝牙未就绪，请检查盒子的蓝牙开关', 'NotAuthorized':'盒子未授权蓝牙操作',
                    'AccessDenied':'盒子未授权蓝牙操作','InProgress':'蓝牙正忙，请稍后重试',
                    'AuthenticationFailed':'配对失败，请重新开启外设配对模式', 'AuthenticationCanceled':'配对已取消',
                    'NoReply':'蓝牙操作超时，请重试'}.get(name,'蓝牙操作未完成，请检查外设并重试'))
