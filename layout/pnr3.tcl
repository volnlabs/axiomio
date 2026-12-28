add_global_connection -net VPWR -pin_pattern {^VDD$} -power
add_global_connection -net VGND -pin_pattern {^VSS$} -ground
global_connect
set_voltage_domain -name CORE -power VPWR -ground VGND
define_pdn_grid -name g -voltage_domains CORE
add_pdn_stripe -grid g -layer Metal1 -width 0.44 -followpins
add_pdn_stripe -grid g -layer Metal4 -width 2.1 -pitch 50 -offset 10 -spacing 2
add_pdn_connect -grid g -layers {Metal1 Metal4}
pdngen
say power
set_wire_rc -signal -layer Metal3
set_wire_rc -clock -layer Metal4
set_routing_layers -signal Metal2-Metal4 -clock Metal3-Metal4
set_global_routing_layer_adjustment Metal2-Metal4 0.25
remove_buffers
global_placement -density 0.60 -timing_driven -routability_driven
say globalplaced
estimate_parasitics -placement
repair_design -slew_margin 10 -cap_margin 10
repair_tie_fanout -separation 0 sg13cmos5l_tiehi/L_HI
repair_tie_fanout -separation 0 sg13cmos5l_tielo/L_LO
detailed_placement
say placed
report_worst_slack -max
repair_clock_inverters
clock_tree_synthesis -root_buf sg13cmos5l_buf_16 -buf_list "sg13cmos5l_buf_8 sg13cmos5l_buf_4 sg13cmos5l_buf_2" -sink_clustering_enable
set_propagated_clock [all_clocks]
estimate_parasitics -placement
repair_clock_nets
detailed_placement
estimate_parasitics -placement
repair_timing -setup -setup_margin 0.3
repair_timing -hold -hold_margin 0.1 -allow_setup_violations
detailed_placement
check_placement -verbose
say cts
report_worst_slack -max
report_worst_slack -min
write_db cts.odb
