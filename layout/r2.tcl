proc say {m} { exec date >@ stdout; puts "=== $m"; flush stdout }
define_corners slow typ fast
foreach {c f} {slow slow_1p08V_125C typ typ_1p20V_25C fast fast_1p32V_m40C} { read_liberty -corner $c pdk/sg13cmos5l_stdcell_$f.lib }
read_db cts.odb
create_clock -name clk -period $period [get_ports clk]
set_clock_uncertainty 0.25 [get_clocks clk]
set_input_delay [expr 0.2*$period] -clock clk [all_inputs -no_clocks]
set_output_delay [expr 0.2*$period] -clock clk [all_outputs]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin X [all_inputs]
set_load 0.006 [all_outputs]
set_timing_derate -early 0.95; set_timing_derate -late 1.05
set_max_fanout 10 [current_design]
set_dont_use {*sighold* *slgcp* *lgcp* *dlh* *ebufn* *einv* }
set_propagated_clock [all_clocks]
set_wire_rc -signal -layer Metal3
set_wire_rc -clock -layer Metal4
set_routing_layers -signal Metal2-Metal4 -clock Metal3-Metal4
set_global_routing_layer_adjustment Metal2-Metal4 0.25
set_thread_count 2
