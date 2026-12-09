import {SaleOrderLineProductField} from "@sale/js/sale_product_field";
import {x2ManyCommands} from "@web/core/orm_service";
import {useService} from "@web/core/utils/hooks";
import {patch} from "@web/core/utils/patch";
import {serializeDateTime} from "@web/core/l10n/dates";

/**
 * Configuration a configurator dialog handed back on close, or null when it was
 * cancelled: the Cancel button (``special``), the dialog's close button or
 * Escape (``dismiss``), or any close that carries no configuration.
 *
 * @param {Object|undefined} closeInfo
 * @param {String} key "tripConfiguration" or "ticketConfiguration"
 * @returns {Object|null}
 */
export function configuratorResult(closeInfo, key) {
    if (!closeInfo || closeInfo.special || closeInfo.dismiss) {
        return null;
    }
    return closeInfo[key] || null;
}

patch(SaleOrderLineProductField.prototype, {
    setup() {
        super.setup(...arguments);
        this.action = useService("action");
    },

    async _onProductUpdate() {
        await super._onProductUpdate(...arguments);
        if (this.props.record.data.has_trip_product === true) {
            this._openTripConfigurator();
        } else if (this.props.record.data.seat_ticket === true) {
            this._openTicketConfigurator();
        }
    },

    onEditConfiguration() {
        if (
            this.props.record.data.has_trip_product === true ||
            this.props.record.data.tms_scheduled_date_start
        ) {
            this._openTripConfigurator();
        } else if (
            this.props.record.data.seat_ticket === true ||
            this.props.record.data.tms_trip_ticket_id
        ) {
            this._openTicketConfigurator();
        } else {
            super.onEditConfiguration(...arguments);
        }
    },

    get hasConfigurationButton() {
        return (
            super.hasConfigurationButton ||
            this.props.record.data.has_trip_product === true ||
            this.props.record.data.tms_scheduled_date_start ||
            this.props.record.data.seat_ticket === true ||
            this.props.record.data.tms_trip_ticket_id
        );
    },

    /**
     * Context the trip configurator opens with: the line's current trip values
     * as the wizard's defaults. Extend it to hand the wizard more of them.
     *
     * @returns {Object}
     */
    _tripConfiguratorContext() {
        const actionContext = {
            default_product_template_id: this.props.record.data.product_template_id.id,
        };
        if (this.props.record.data.tms_origin_id) {
            actionContext.default_origin = this.props.record.data.tms_origin_id.id;
        }
        if (this.props.record.data.tms_destination_id) {
            actionContext.default_destination =
                this.props.record.data.tms_destination_id.id;
        }
        if (this.props.record.data.tms_scheduled_date_start) {
            actionContext.default_start = serializeDateTime(
                this.props.record.data.tms_scheduled_date_start
            );
        }
        if (this.props.record.data.tms_scheduled_date_end) {
            actionContext.default_end = serializeDateTime(
                this.props.record.data.tms_scheduled_date_end
            );
        }
        if (this.props.record.data.tms_route_flag) {
            actionContext.default_has_route = this.props.record.data.tms_route_flag;
        }
        if (this.props.record.data.tms_route_id) {
            actionContext.default_route = this.props.record.data.tms_route_id.id;
        }
        if (this.props.record.resId) {
            actionContext.default_order_line_id = this.props.record.resId;
        }
        return actionContext;
    },

    async _openTripConfigurator() {
        const actionContext = this._tripConfiguratorContext();
        this.action.doAction("tms_sale.action_view_trip_sale_order_line", {
            additionalContext: actionContext,
            onClose: async (closeInfo) => {
                const tripConfiguration = configuratorResult(
                    closeInfo,
                    "tripConfiguration"
                );
                if (!tripConfiguration) {
                    // Wizard popup closed or 'Cancel' button triggered
                    if (
                        (!this.props.record.data.tms_origin_id &&
                            !this.props.record.data.tms_route_flag) ||
                        (!this.props.record.data.tms_destination_id &&
                            !this.props.record.data.tms_route_flag) ||
                        !this.props.record.data.tms_scheduled_date_start ||
                        !this.props.record.data.tms_scheduled_date_end ||
                        (!this.props.record.data.tms_route_id &&
                            this.props.record.data.tms_route_flag)
                    ) {
                        // Remove product if trip configuration was cancelled.
                        this.props.record.update({
                            [this.props.name]: undefined,
                        });
                    }
                } else {
                    this.props.record.update(tripConfiguration);
                }
            },
        });
    },

    async _openTicketConfigurator() {
        const actionContext = {
            default_product_template_id: this.props.record.data.product_template_id.id,
        };
        if (this.props.record.data.tms_trip_ticket_id) {
            actionContext.default_trip_id =
                this.props.record.data.tms_trip_ticket_id.id;
        }
        if (this.props.record.data.tms_ticket_ids) {
            actionContext.default_ticket_ids =
                this.props.record.data.tms_ticket_ids.currentIds;
        }
        if (this.props.record.resId) {
            actionContext.default_order_line_id = this.props.record.resId;
        }
        this.action.doAction("tms_sale.action_view_seat_ticket_sale_order_line", {
            additionalContext: actionContext,
            onClose: async (closeInfo) => {
                const ticketConfiguration = configuratorResult(
                    closeInfo,
                    "ticketConfiguration"
                );
                if (!ticketConfiguration) {
                    if (!this.props.record.data.tms_trip_ticket_id) {
                        // Remove product if trip configuration was cancelled.
                        this.props.record.update({
                            [this.props.name]: undefined,
                        });
                    }
                } else {
                    const {tms_trip_ticket_id, tms_ticket_ids} = ticketConfiguration;
                    this.props.record.update({
                        tms_trip_ticket_id,
                        tms_ticket_ids: [x2ManyCommands.set(tms_ticket_ids)],
                    });
                }
            },
        });
    },
});
