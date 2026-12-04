# usb_kvm
Linux Python app to setup monitor input switching to make KVM with cheap USB switching hub

Tested on ubuntu 24.04 Python 3.12.3
With UGREEN switch https://www.amazon.co.uk/UGREEN-Selector-High-Speed-Peripheral-Compatible/dp/B01N6GD9JO but could even work with manually unplugging usb keyboard dongle and moving between computers.

# usage
copy usb_kvm_core.py usb_kvm.py to ~/bin
make them executable
run usb_kvm.py to setup

![alt text](setup.png "Setup")