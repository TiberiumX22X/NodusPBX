# NodusPBX: общий адрес двух узлов. Создаётся командой nodus-ha keepalived-conf.
# Оба узла стартуют как BACKUP и без вытеснения (nopreempt): вернувшийся узел сам адрес не забирает.
global_defs {
    enable_script_security
    script_user root
}

vrrp_script nodus_check {
    script "/usr/local/bin/nodus-ha check"
    interval 3
    timeout 10
    fall 3
    rise 2
    weight -60
}

vrrp_instance NODUS {
    state @STATE@
    interface @IFACE@
    virtual_router_id @VRID@
    priority @PRIO@
    nopreempt
    advert_int 1
    unicast_src_ip @SELF@
    unicast_peer {
        @PEER@
    }
    authentication {
        auth_type PASS
        auth_pass @PASS@
    }
    virtual_ipaddress {
        @VIP@/@PREFIX@ dev @IFACE@
    }
    track_script {
        nodus_check
    }
    notify_master "/usr/local/bin/nodus-ha notify master"
    notify_backup "/usr/local/bin/nodus-ha notify backup"
    notify_fault  "/usr/local/bin/nodus-ha notify fault"
}
