; AMI для NodusPBX (оповещение, прослушивание): только с этого сервера.
[general]
enabled = yes
port = @AMI_PORT@
bindaddr = 127.0.0.1

[nodus]
secret = @AMI_SECRET@
deny = 0.0.0.0/0.0.0.0
permit = 127.0.0.1/255.255.255.255
read = system,call,originate,reporting,security
write = system,call,originate,reporting,command
